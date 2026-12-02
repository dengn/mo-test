"""Build a lockfile-only patch and replay it from the exact source copy."""
import difflib
import hashlib
import os
import subprocess
from pathlib import Path
from component_trial import dump
from project_catalog import names

root=Path(__file__).resolve().parents[1]
out=root/"results"
reports=out/"dependency-lock-patches"
def digest(data):
    return hashlib.sha256(data).hexdigest()

def receipt(key,manager,lock,manifest):
    source=root/"sources"/key
    original=(source/lock).read_bytes()
    head=subprocess.check_output(["git","-C",source,"rev-parse","HEAD"],text=True).strip()
    return original,dict(project=names[key],application_commit=head,package_manager=manager,lockfile=lock,
                         changed_manifest=manifest,primary_lock_sha256=digest(original))

def save(key,manager,original,working,report):
    after=working.read_bytes()
    report["result_lock_sha256"]=digest(after)
    if after!=original:
        path=report["lockfile"]
        diff="diff --git a/"+path+" b/"+path+"\n"+"".join(difflib.unified_diff(original.decode().splitlines(True),
            after.decode().splitlines(True),fromfile="a/"+path,tofile="b/"+path,n=3))
        patch=reports/(key+"-"+manager+"-lock.patch")
        temp=patch.with_suffix(".part")
        temp.write_text(diff)
        working.write_bytes(original)
        subprocess.run(["git","apply","-p"+str(len(Path(path).parts)),temp],cwd=working.parent,check=True,capture_output=True)
        assert working.read_bytes()==after
        temp.replace(patch)
        report.update(companion_patch=patch.name,companion_patch_sha256=digest(patch.read_bytes()),patch_replay_matches=True)
    dump(reports/(key+"-"+manager+".json"),report)
