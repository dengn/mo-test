"""Preserve primary driver errors and verify atomic rejection and recovery using Chat UI's settings store."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from app_sweep import create
from component_trial import dump
from mongo_reference import reference
from payload_fixture import material

root=Path(__file__).resolve().parents[1]
database=sys.argv[1]
folder=root/"results"/database
folder.mkdir()
kit=root/"npm-chatui-rollback"
shutil.copyfile(root/"bench/chatui-field-case.ts",kit/"field-case.ts")
create(database)
results={}
functional={}
for backend in ("mongodb","matrixone"):
    with contextlib.ExitStack() as stack:
        env=dict(os.environ)
        env.pop("LOCAL_MONGODB_URL",None)
        env.pop("CHATUI_MATRIXONE_SETTINGS_URL",None)
        env["CHATUI_RECEIPT"]=str(folder/(backend+"-settings.json"))
        if backend=="mongodb":
            env["LOCAL_MONGODB_URL"]=stack.enter_context(reference(folder))
        else:
            env["CHATUI_MATRIXONE_SETTINGS_URL"]="mysql://root:111@127.0.0.1:16001/"+database
        cmd=[root/"npm-vane/node_modules/.bin/tsx"]
        for phase in ("warm","cold"):
            subprocess.run([*cmd,kit/"case.ts",phase],cwd=kit,env=env,check=True,timeout=90)
        functional[backend]=json.loads(Path(env["CHATUI_RECEIPT"]).read_text())
        records={}
        for phase in ("write","reopen"):
            file=folder/(backend+"-"+phase+".json")
            subprocess.run([*cmd,kit/"field-case.ts",phase,file],cwd=kit,env=env,check=True,timeout=120)
            records[phase]=json.loads(file.read_text())
        write=records["write"]
        assert records["reopen"]["retainedSha256"]==hashlib.sha256(material(write["accepted"]).encode()).hexdigest()
        assert records["reopen"]["laterWriteVerified"]
        results[backend]=records
assert functional["mongodb"]==functional["matrixone"]
patch=root/"results/chatui-field-compatibility/rollback.patch"
dump(folder/"verified.json",dict(project="chatui",functional_results= functional,
     build=json.loads((folder.parent/"main-live-verified.json").read_text())["sha"],
     candidate_patch_sha256=hashlib.sha256(patch.read_bytes()).hexdigest(),backends=results))
