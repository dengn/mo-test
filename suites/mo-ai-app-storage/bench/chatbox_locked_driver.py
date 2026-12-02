"""Install the driver closure selected by Chatbox's frozen project lock and compare the real history API on both databases."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import yaml
from app_sweep import create
from component_trial import dump
from js_lock_validation import out,reports,root

def run(name):
    folder=out/name
    folder.mkdir()
    proof=json.loads((reports/"chatbox-pnpm.json").read_text())
    assert proof["frozen_workspace_lock_exit"]==0
    tools=Path(os.environ.get("CAMPAIGN_LOCK_TOOLS","/tmp/mo-ai-lock-managers/node_modules"))
    node=tools/"node-linux-x64/bin/node"
    pnpm=tools/"pchat/bin/pnpm.cjs"
    with tempfile.TemporaryDirectory() as temp,(out/".measurement-window.lock").open("a") as gate:
        fcntl.flock(gate,fcntl.LOCK_SH)
        stage=Path(temp)
        source=root/"sources/chatbox"
        lock=stage/"pnpm-lock.yaml"
        shutil.copyfile(source/lock.name,lock)
        patch=reports/proof["companion_patch"]
        assert hashlib.sha256(patch.read_bytes()).hexdigest()==proof["companion_patch_sha256"]
        subprocess.run(["git","apply",patch],cwd=stage,check=True)
        assert hashlib.sha256(lock.read_bytes()).hexdigest()==proof["result_lock_sha256"]
        full=yaml.load(lock.read_bytes(),Loader=yaml.CSafeLoader)
        entry=full["importers"]["."]["dependencies"]["mysql2"]
        reduced=dict(lockfileVersion=full["lockfileVersion"],settings=full["settings"],importers={".":{"dependencies":{"mysql2":entry}}},packages=full["packages"],snapshots=full["snapshots"])
        dump(stage/"package.json",dict(name="chatbox-history-lock-check",version="1.0.0",private=True,dependencies={"mysql2":entry["specifier"]}))
        with lock.open("w") as f:yaml.dump(reduced,f,Dumper=yaml.CSafeDumper,sort_keys=False,allow_unicode=True)
        compact_digest=hashlib.sha256(lock.read_bytes()).hexdigest()
        env=dict(os.environ,CI="true",PATH=str(node.parent)+":"+os.environ["PATH"],XDG_DATA_HOME="/tmp/mo-ai-lock-manager-data",XDG_CACHE_HOME="/tmp/mo-ai-lock-manager-usercache",npm_config_registry="https://registry.npmjs.org")
        subprocess.run([node,pnpm,"install","--ignore-scripts","--frozen-lockfile"],cwd=stage,env=env,check=True,timeout=100)
        assert hashlib.sha256(lock.read_bytes()).hexdigest()==compact_digest
        version=subprocess.check_output([node,"-e","require('mysql2/promise');console.log(require('mysql2/package.json').version)"],cwd=stage,text=True).strip()
        assert version==entry["version"].split("(")[0]
        for rel in ("src/renderer/storage/SQLiteImageGenerationStorage.ts","src/renderer/storage/image-history.node.ts","packages/chatbox-core/src/persistence/capacitor-compatible-schema.ts"):
            dest=stage/rel
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(source/rel,dest)
        shutil.copyfile(root/"bench/chatbox-case.ts",stage/"case.ts")
        create(name)
        values={}
        env["PATH"]=str(node.parent)+":"+env["PATH"]
        for backend,target in (("sqlite",(stage/"ref.sqlite").as_uri()),("matrixone","matrixone://root:111@127.0.0.1:16001/"+name)):
            env.update(CHATBOX_TEST_URL=target,CHATBOX_RECEIPT=str(folder/(backend+"-history.json")))
            for phase in ("warm","cold"):
                subprocess.run([node,(root/"npm-vane/node_modules/tsx/dist/cli.mjs").resolve(),stage/"case.ts",phase],cwd=stage,env=env,check=True,timeout=90)
            values[backend]=json.loads(Path(env["CHATBOX_RECEIPT"]).read_text())
        assert values["sqlite"]==values["matrixone"]
        build=json.loads((out/"main-live-verified.json").read_text())
        dump(folder/"verified.json",dict(project=proof["project"],build=build["sha"],binary_sha256=build["binary_sha256"],app_commit=proof["application_commit"],
            companion_patch_sha256=proof["companion_patch_sha256"],whole_project_lock_sha256=proof["result_lock_sha256"],driver_closure_lock_sha256=compact_digest,
            tested_driver=version,tested_node=subprocess.check_output([node,"--version"],text=True).strip(),driver_integrity=full["packages"]["mysql2@"+version]["resolution"]["integrity"],
            reference="SQLite",cold_in_separate_process=True,matched=values["sqlite"]))
if __name__=="__main__":
    import sys
    run(sys.argv[1])
