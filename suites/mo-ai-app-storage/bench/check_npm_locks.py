"""Replay the tested npm manifest change and validate companion lockfiles for reproducible clean installs."""
import difflib
import fnmatch
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from component_trial import dump
from project_catalog import names

root=Path(__file__).resolve().parents[1]
out=root/"results"
reports=out/"dependency-lock-patches"
reports.mkdir(exist_ok=True)
specs={
    "agentsbuilder":("src/packages/oab-vector-store","src/packages/oab-vector-store",["mysql2"]),
    "librechat":(".","packages/data-schemas",["mysql2"]),
    "ogam":(".",".",["sync-mysql"]),
    "orkas":(".",".",["mysql2","sync-mysql"]),
    "promptfoo":(".",".",["mysql2"]),
    "chatui":(".",".",["mysql2"]),
    "gruai":(".",".",["mysql2"]),
    "deplao":(".",".",["sync-mysql"]),
}
def digest(data):return hashlib.sha256(data).hexdigest()
def npm(directory,*args,offline=True):
    return subprocess.run(["npm",*args,"--cache",root.parent/"cache/npm",*(["--offline"] if offline else ["--registry=https://registry.npmjs.org","--fetch-retries=1","--fetch-timeout=18000"]),"--ignore-scripts","--no-audit","--no-fund"],
                          cwd=directory,capture_output=True,text=True,timeout=240,
                          env=dict(os.environ,npm_config_update_notifier="false"))

def verify(key,package_root,application,dependencies):
    source=(root/"sources"/key).resolve()
    package=source/package_root
    manifest=json.loads((source/application/"package.json").read_text())
    orig=(package/"package-lock.json").read_bytes()
    prior=json.loads(orig)
    location=(source/application).relative_to(package).as_posix()
    location="" if location=="." else location
    sections={d:next(field for field in ("dependencies","optionalDependencies") if d in manifest.get(field,{})) for d in dependencies}
    declared={d:manifest[field][d] for d,field in sections.items()}
    def matches(packages,d):
        return packages.get(location,{}).get(sections[d],{}).get(d)==declared[d] and any(name.endswith("node_modules/"+d) and item.get("version") and item.get("integrity") for name,item in packages.items())
    missing=[d for d in dependencies if not matches(prior["packages"],d)]
    path=str((package/"package-lock.json").relative_to(source))
    result=dict(project=names[key],package_manager="npm",lockfile=path,changed_manifest=str((source/application/"package.json").relative_to(source)),
        declared=declared,missing_from_primary_lock=missing,
        primary_lock_sha256=digest(orig),npm_version=subprocess.check_output(["npm","--version"],text=True).strip())
    with (out/".measurement-window.lock").open("a") as gate,tempfile.TemporaryDirectory() as scratch:
        fcntl.flock(gate,fcntl.LOCK_SH)
        stage=Path(scratch)
        tree=subprocess.check_output(["git","-C",source,"ls-tree","-rz","HEAD"]).decode().split("\0")
        head=subprocess.check_output(["git","-C",source,"rev-parse","HEAD"],text=True).strip()
        result["application_commit"]=head
        workspaces=json.loads((package/"package.json").read_text()).get("workspaces",[])
        if isinstance(workspaces,dict):workspaces=workspaces.get("packages",[])
        for entry in filter(None,tree):
            gitinfo,tracked=entry.split("\t",1)
            if Path(tracked).name!="package.json":continue
            actual=source/tracked
            if not actual.is_relative_to(package):continue
            local=actual.relative_to(package)
            if str(local)!="package.json" and not any(fnmatch.fnmatch(local.parent.as_posix(),w) and local.parent.as_posix().count("/")==w.count("/") for w in workspaces):continue
            copy=stage/local
            copy.parent.mkdir(parents=True,exist_ok=True)
            if actual.is_file():shutil.copyfile(actual,copy)
            else:
                blob=gitinfo.split()[2]
                read=subprocess.run(["git","-C",source,"cat-file","blob",blob],capture_output=True,env=dict(os.environ,GIT_NO_LAZY_FETCH="1"))
                if read.returncode==0:body=read.stdout
                else:
                    url=f"https://raw.githubusercontent.com/{names[key]}/{head}/{urllib.parse.quote(tracked)}"
                    with urllib.request.urlopen(url,timeout=20) as response:body=response.read()
                assert hashlib.sha1(b"blob "+str(len(body)).encode()+b"\0"+body).hexdigest()==blob,tracked
                copy.write_bytes(body)
        if (package/".npmrc").is_file():shutil.copyfile(package/".npmrc",stage/".npmrc")
        lock=stage/"package-lock.json"
        lock.write_bytes(orig)
        if missing:
            resolved=npm(stage,"install","--package-lock-only")
            result["offline_resolver_exit"]=resolved.returncode
            if resolved.returncode or not all(matches(json.loads(lock.read_text())["packages"],d) for d in dependencies):
                lock.write_bytes(orig)
                result["offline_resolver_error"]=resolved.stderr[-1500:] or "Registry package version or integrity missing from the offline result."
                resolved=npm(stage,"install","--package-lock-only",offline=False)
                result["registry_resolver_exit"]=resolved.returncode
                if resolved.returncode:result["registry_resolver_error"]=resolved.stderr[-1500:]
        post=lock.read_bytes()
        data=json.loads(post)
        stored=data["packages"].get(location,{}).get("dependencies",{})
        result["lock_matches_direct_specs"]=all(matches(data["packages"],d) for d in dependencies)
        if result["lock_matches_direct_specs"]:
            check=npm(stage,"ci","--dry-run")
            result["clean_install_dry_run_exit"]=check.returncode
            if check.returncode:
                result["offline_install_error"]=check.stderr[-1500:]
                check=npm(stage,"ci","--dry-run",offline=False)
                result["registry_clean_install_dry_run_exit"]=check.returncode
                if check.returncode:result["install_error"]=check.stderr[-1500:]
            valid_install=check.returncode==0
            check=npm(stage,"ls","--package-lock-only","--all","--json",*dependencies)
            result["dependency_tree_exit"]=check.returncode
            if check.returncode:result["tree_error"]=check.stderr[-1000:]
            else:result["resolved_dependency_tree"]=json.loads(check.stdout)
            result["result_lock_sha256"]=digest(post)
            if missing and post!=orig and check.returncode==0 and valid_install:
                diff="diff --git a/"+path+" b/"+path+"\n"+"".join(difflib.unified_diff(
                    orig.decode().splitlines(True),post.decode().splitlines(True),fromfile="a/"+path,tofile="b/"+path,n=3))
                patch=reports/(key+"-npm-lock.patch")
                patch.write_text(diff)
                lock.write_bytes(orig)
                applied=subprocess.run(["git","apply","-p"+str(len(Path(path).parts)),patch.resolve()],cwd=stage,capture_output=True,text=True)
                if applied.returncode or lock.read_bytes()!=post:
                    raise ValueError(f"{key} companion replay failed {applied.stderr}")
                result.update(companion_patch=patch.name,companion_patch_sha256=digest(patch.read_bytes()))
    dump(reports/(key+"-npm.json"),result)
    print(key,missing,result["lock_matches_direct_specs"],result.get("clean_install_dry_run_exit"),flush=True)

for key,arguments in specs.items():
    if len(sys.argv)>1 and key not in sys.argv[1:]:continue
    try:verify(key,*arguments)
    except Exception as exc:
        dump(reports/(key+"-npm.json"),dict(project=names[key],package_manager="npm",error=str(exc),error_type=type(exc).__name__))
        print(key,type(exc).__name__,str(exc),flush=True)
