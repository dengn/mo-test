"""Replay the tested npm manifest change and validate companion lockfiles for reproducible clean installs."""
import difflib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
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
def npm(directory,*args):
    return subprocess.run(["npm",*args,"--cache",root.parent/"cache/npm","--offline","--ignore-scripts","--no-audit","--no-fund"],
                          cwd=directory,capture_output=True,text=True,timeout=150,
                          env=dict(os.environ,npm_config_update_notifier="false"))

for key,(package_root,application,dependencies) in specs.items():
    source=(root/"sources"/key).resolve()
    package=source/package_root
    manifest=json.loads((source/application/"package.json").read_text())
    orig=(package/"package-lock.json").read_bytes()
    prior=json.loads(orig)
    location=(source/application).relative_to(package).as_posix()
    location="" if location=="." else location
    edges=prior["packages"].get(location,{}).get("dependencies",{})
    missing=[d for d in dependencies if edges.get(d)!=manifest["dependencies"][d] or not any(name.endswith("node_modules/"+d) for name in prior["packages"])]
    path=str((package/"package-lock.json").relative_to(source))
    result=dict(project=names[key],package_manager="npm",lockfile=path,changed_manifest=str((source/application/"package.json").relative_to(source)),
        declared={d:manifest["dependencies"][d] for d in dependencies},missing_from_primary_lock=missing,
        primary_lock_sha256=digest(orig),npm_version=subprocess.check_output(["npm","--version"],text=True).strip())
    with (out/".measurement-window.lock").open("a") as gate,tempfile.TemporaryDirectory() as scratch:
        fcntl.flock(gate,fcntl.LOCK_SH)
        stage=Path(scratch)
        paths=subprocess.check_output(["git","-C",source,"ls-tree","-r","--name-only","-z","HEAD"]).decode().split("\0")
        for tracked in paths:
            if Path(tracked).name!="package.json":continue
            actual=source/tracked
            if not actual.is_relative_to(package):continue
            copy=stage/actual.relative_to(package)
            copy.parent.mkdir(parents=True,exist_ok=True)
            if actual.is_file():shutil.copyfile(actual,copy)
            else:copy.write_bytes(subprocess.check_output(["git","-C",source,"show","HEAD:"+tracked],env=dict(os.environ,GIT_NO_LAZY_FETCH="1")))
        lock=stage/"package-lock.json"
        lock.write_bytes(orig)
        if missing:
            resolved=npm(stage,"install","--package-lock-only")
            result["offline_resolver_exit"]=resolved.returncode
            if resolved.returncode:result["resolver_error"]=resolved.stderr[-1500:]
        post=lock.read_bytes()
        data=json.loads(post)
        stored=data["packages"].get(location,{}).get("dependencies",{})
        result["lock_matches_direct_specs"]=all(stored.get(d)==manifest["dependencies"][d] for d in dependencies)
        if result["lock_matches_direct_specs"]:
            check=npm(stage,"ci","--dry-run")
            result["clean_install_dry_run_exit"]=check.returncode
            if check.returncode:result["install_error"]=check.stderr[-1500:]
            check=npm(stage,"ls","--package-lock-only","--all","--json",*dependencies)
            result["dependency_tree_exit"]=check.returncode
            if check.returncode:result["tree_error"]=check.stderr[-1000:]
            else:result["resolved_dependency_tree"]=json.loads(check.stdout)
            result["result_lock_sha256"]=digest(post)
            if missing and post!=orig and check.returncode==0:
                diff="diff --git a/"+path+" b/"+path+"\n"+"".join(difflib.unified_diff(
                    orig.decode().splitlines(True),post.decode().splitlines(True),fromfile="a/"+path,tofile="b/"+path,n=3))
                patch=reports/(key+"-npm-lock.patch")
                patch.write_text(diff)
                result.update(companion_patch=patch.name,companion_patch_sha256=digest(patch.read_bytes()))
    dump(reports/(key+"-npm.json"),result)
    print(key,missing,result["lock_matches_direct_specs"],result.get("clean_install_dry_run_exit"),flush=True)
