"""Use each project's native package manager to update and frozen-validate its workspace driver dependency."""
import concurrent.futures
import fcntl
import fnmatch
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
import yaml
from component_trial import dump
from js_lock_validation import digest,out,receipt,reports,root,save
from project_catalog import names

tools=Path(os.environ.get("CAMPAIGN_LOCK_TOOLS","/tmp/mo-ai-lock-managers/node_modules"))
specs={
    "archon":("bun",".","packages/core","mysql2"),
    "chatbox":("pchat",".",".","mysql2"),
    "lmnr":("plmnr","frontend",".","mysql2"),
    "openclaw":("pclaw",".","extensions/team-reports","sync-mysql"),
    "librechat":("bun",".","packages/data-schemas","mysql2"),
}
def hydrate(source,package,stage,repo,head,manager):
    manifest=json.loads((package/"package.json").read_text())
    patterns=manifest.get("workspaces",[])
    config=package/"pnpm-workspace.yaml"
    if config.is_file():
        setting=yaml.safe_load(config.read_bytes())
        patterns=setting.get("packages",patterns)
    if isinstance(patterns,dict):patterns=patterns.get("packages",[])
    entries=subprocess.check_output(["git","-C",source,"ls-tree","-rz","HEAD"]).decode().split("\0")
    def wanted(path):
        if path in ("package.json","pnpm-workspace.yaml",".npmrc",".pnpmfile.cjs","bunfig.toml"):return True
        if path.startswith("patches/") and path.endswith(".patch"):return True
        where=Path(path)
        return where.name=="package.json" and any(fnmatch.fnmatch(where.parent.as_posix(),w) and where.parent.as_posix().count("/")==w.count("/") for w in patterns)
    requested=[]
    for line in filter(None,entries):
        info,tracked=line.split("\t",1)
        local=source/tracked
        if not local.is_relative_to(package):continue
        rel=local.relative_to(package)
        if not wanted(str(rel)):continue
        requested.append((local,stage/rel,info.split()[2],tracked))
    cache=Path("/tmp/mo-ai-workspace-lock-blobs")
    cache.mkdir(exist_ok=True)
    def copy(item):
        local,target,oid,tracked=item
        target.parent.mkdir(exist_ok=True,parents=True)
        if local.is_file():
            shutil.copyfile(local,target)
            return
        if (cache/oid).is_file():body=(cache/oid).read_bytes()
        else:
            blob=subprocess.run(["git","-C",source,"cat-file","blob",oid],capture_output=True,env=dict(os.environ,GIT_NO_LAZY_FETCH="1"))
            if blob.returncode==0:body=blob.stdout
            else:
                remote="https://raw.githubusercontent.com/"+repo+"/"+head+"/"+urllib.parse.quote(tracked)
                with urllib.request.urlopen(remote,timeout=25) as reply:body=reply.read()
        assert hashlib.sha1(b"blob "+str(len(body)).encode()+b"\0"+body).hexdigest()==oid
        target.write_bytes(body)
        with tempfile.NamedTemporaryFile(dir=cache,delete=False) as handle:
            handle.write(body)
        Path(handle.name).replace(cache/oid)
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as workers:list(workers.map(copy,requested))
    return len(requested)

def verify(key,tool,scope,app,dep):
    source=(root/"sources"/key).resolve()
    folder=source/scope
    location=Path(app).as_posix()
    manager="bun" if tool=="bun" else "pnpm"
    lockname="bun.lock" if manager=="bun" else "pnpm-lock.yaml"
    manifest=folder/app/"package.json"
    data=json.loads(manifest.read_bytes())
    original,info=receipt(key,manager,str((folder/lockname).relative_to(source)),str(manifest.relative_to(source)))
    spec=data["dependencies"][dep]
    if tool=="bun":binary=[tools/"@oven/bun-linux-x64/bin/bun"]
    elif tool=="pchat":binary=[tools/"node-linux-x64/bin/node",tools/"pchat/bin/pnpm.cjs"]
    else:binary=["node",tools/tool/"bin/pnpm.mjs"]
    env=dict(os.environ,CI="true",npm_config_registry="https://registry.npmjs.org",PNPM_HOME="/tmp/mo-ai-validation-pnpm",XDG_CACHE_HOME="/tmp/mo-ai-lock-manager-usercache",XDG_DATA_HOME="/tmp/mo-ai-lock-manager-data",XDG_STATE_HOME="/tmp/mo-ai-lock-manager-state")
    if tool=="pchat":env["PATH"]=str((tools/"node-linux-x64/bin").resolve())+":"+env["PATH"]
    with tempfile.TemporaryDirectory() as temp:
        stage=Path(temp)
        count=hydrate(source,folder,stage,names[key],info["application_commit"],manager)
        lock=stage/lockname
        lock.write_bytes(original)
        cmd=binary+["install","--lockfile-only","--ignore-scripts"]
        if tool=="bun":cmd+=["--cache-dir=/tmp/mo-ai-lock-bun-cache"]
        def run(options):
            return subprocess.run(cmd+options,cwd=stage,env=env,capture_output=True,text=True,timeout=210)
        with (out/".measurement-window.lock").open("a") as gate:
            fcntl.flock(gate,fcntl.LOCK_SH)
            info.update(managed_files=count,version=subprocess.check_output(binary+["--version"],cwd=stage,env=env,text=True).strip(),declared={dep:spec})
            before=run(["--frozen-lockfile","--offline"])
            info["original_frozen_exit"]=before.returncode
            info["original_frozen_message"]=(before.stdout+before.stderr)[-650:]
            lock.write_bytes(original)
            attempt=run([] if manager=="bun" else ["--no-frozen-lockfile"])
            info.update(resolve_exit=attempt.returncode,resolve_message=(attempt.stdout+attempt.stderr)[-1150:])
            if attempt.returncode:
                dump(reports/(key+"-"+manager+".json"),info)
                return
            expected=lock.read_bytes()
            frozen=run(["--frozen-lockfile","--offline"])
            info.update(frozen_workspace_lock_exit=frozen.returncode,frozen_message=(frozen.stdout+frozen.stderr)[-1000:])
            if frozen.returncode or lock.read_bytes()!=expected:
                dump(reports/(key+"-"+manager+".json"),info)
                return
            if manager=="bun":
                js="const x=Bun.JSONC.parse(await Bun.file('bun.lock').text()); console.log(JSON.stringify([x.workspaces[process.argv[1]]?.dependencies?.[process.argv[2]],Object.entries(x.packages).filter(([k])=>k===process.argv[2]||k.endsWith('/'+process.argv[2])).map(([k,v])=>v[0])]))"
                spec_check,versions=json.loads(subprocess.check_output(binary+["-e",js,"" if location=="." else location,dep],cwd=stage,text=True))
            else:
                docs=list(yaml.load_all(expected,Loader=yaml.CSafeLoader))
                for doc in reversed(docs):
                    rec=doc.get("importers",{}).get(location,{}).get("dependencies",{}).get(dep,{})
                    if rec:break
                spec_check,versions=rec.get("specifier"),[rec.get("version")]
            info["resolved_database_dependency"]=versions
            if spec_check!=spec or not all(versions) or not versions:raise ValueError("new workspace dependency absent in frozen lock")
            info["check_scope"]="Native package manager resolved complete workspace metadata and checked its lock with frozen offline flags and lifecycle scripts disabled."
            save(key,manager,original,lock,info)
            print(key,versions,flush=True)

for key,args in specs.items():
    if len(sys.argv)>1 and key not in sys.argv[1:]:continue
    try:verify(key,*args)
    except Exception as exc:
        manager="bun" if args[0]=="bun" else "pnpm"
        dump(reports/(key+"-"+manager+".json"),dict(project=names[key],package_manager=manager,error=str(exc),error_type=type(exc).__name__))
        print(key,type(exc).__name__,str(exc),flush=True)
