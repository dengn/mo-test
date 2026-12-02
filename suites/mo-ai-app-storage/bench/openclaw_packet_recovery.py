"""Retry a report finish from a newly launched application process after the packet ceiling."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from app_sweep import create
from component_trial import dump

root=Path(__file__).resolve().parents[1]
db=sys.argv[1]
folder=root/"results"/db
folder.mkdir()
create(db)
kit=root/"npm-openclaw"
shutil.copyfile(root/"bench/openclaw-packet-case.ts",kit/"packet-case.ts")
env=dict(os.environ,PACKET_MATRIXONE_URL="matrixone://root:111@127.0.0.1:16001/"+db,
    NODE_PATH=os.pathsep.join(str(root/d/"node_modules") for d in ("npm-lmnr","npm-ogam")))
result={}
with tempfile.TemporaryDirectory(dir=folder) as reference:
    for backend in ("sqlite","matrixone"):
        result[backend]={}
        for phase in ("write","recover","verify"):
            out=folder/(backend+"-"+phase+".json")
            sqlite=str(Path(reference)/"original.sqlite") if backend=="sqlite" else ":memory:"
            subprocess.run([root/"npm-vane/node_modules/.bin/tsx",kit/"packet-case.ts",backend,phase,sqlite,out],
                cwd=kit,env=env,check=True,timeout=140)
            if out.exists():result[backend][phase]=json.loads(out.read_text())
dump(folder/"verified.json",dict(build=json.loads((folder.parent/"main-live-verified.json").read_text())["sha"],
    attempted_bytes=64*(1<<20),project="openclaw",outcomes=result))
