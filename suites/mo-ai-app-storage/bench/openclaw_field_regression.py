"""Check the previously measured TEXT edge, migration in place and equality with the SQLite journal."""
import json
import os
import shutil
import subprocess
from pathlib import Path
import sys
from app_sweep import create
from component_trial import dump
from workload_metadata import snapshot

root=Path(__file__).resolve().parents[1]
tag=json.loads((root/"results/main-live-verified.json").read_text())["sha"][:8]
name=sys.argv[1]; create(name)
folder=root/"results"/name;folder.mkdir()
snapshot("openclaw",folder,"existing-schema migration")
kit=root/"npm-openclaw"
shutil.copyfile(root/"bench/openclaw-large-case.ts",kit/"large-case.ts")
env=dict(os.environ,NODE_PATH=os.pathsep.join(str(root/d/"node_modules") for d in ("npm-lmnr","npm-ogam")))
subprocess.run([root/"npm-vane/node_modules/.bin/tsx",kit/"large-case.ts",
  "matrixone://root:111@127.0.0.1:16001/"+name,folder/"matched.json"],cwd=kit,env=env,check=True)
rows=json.loads((folder/"matched.json").read_text())
assert sorted(r["bytes"] for r in rows)==[65523,65524,65536]
dump(folder/"verified.json",dict(project="openclaw",migration="in-place TEXT to LONGTEXT",reference="SQLite",
  preserved_previous_row=True,completed_pending_row=True,original_largest_verified_bytes=65523,
  original_first_rejected_bytes=65524,matched=rows))
