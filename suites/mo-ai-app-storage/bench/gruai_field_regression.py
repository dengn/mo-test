"""Exercise the old event column's exact UTF-8 edge and two independent migration callers."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from app_sweep import create
from component_trial import dump
from payload_fixture import material

root=Path(__file__).resolve().parents[1]
database=sys.argv[1]
folder=root/"results"/database
folder.mkdir()
create(database)
docs=folder.parent/"gruai-field-compatibility"
candidate=json.loads((docs/"candidate.json").read_text())
old,new=map(Path,(candidate["original_kit"],candidate["candidate_kit"]))
script=root.name+"-migration-case.ts"
for kit in (old,new):shutil.copyfile(root/"bench/gruai-field-case.ts",kit/script)
results={}
with tempfile.TemporaryDirectory(dir=folder) as tmp:
    for backend in ("sqlite","matrixone"):
        env=dict(os.environ,GRUAI_EVENT_SQLITE_PATH=str(Path(tmp)/"events.sqlite"))
        env.pop("GRUAI_MATRIXONE_URL",None)
        if backend=="matrixone":env["GRUAI_MATRIXONE_URL"]="mysql://root:111@127.0.0.1:16001/"+database
        def call(kit,phase,key,field="metadata",size=None,required=True):
            receipt=folder/f"{backend}-{key}.json"
            return subprocess.run([root/"npm-vane/node_modules/.bin/tsx",kit/script,phase,receipt,key,field],
                cwd=kit,env=env,input=material(size).encode() if size is not None else b"",check=required,
                timeout=100,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        call(old,"write","existing",size=65522)
        if backend=="matrixone":
            failure=call(old,"write","too-wide",size=65523,required=False)
            assert failure.returncode and b"65536" in failure.stderr and b"65535" in failure.stderr,failure.stderr[:900]
            (folder/"old-limit.log").write_bytes(failure.stderr)
            with ThreadPoolExecutor(2) as pool:
                for result in pool.map(lambda n:call(new,"open","migration-"+str(n)),(1,2)):result.check_returncode()
        rows={}
        for key,field,size in (("existing","metadata",65522),("too-wide","metadata",65523),("metadata","metadata",262144),
                               ("message","message",65536),("project","project",65536)):
            if key!="existing":call(new,"write",key,field,size)
            call(new,"read",key,field)
            observed=json.loads((folder/f"{backend}-{key}.json").read_text())
            assert observed=={"bytes":size,"sha256":hashlib.sha256(material(size).encode()).hexdigest()}
            rows[key]=observed
        results[backend]=rows
assert results["sqlite"]==results["matrixone"]
dump(folder/"verified.json",dict(build=json.loads((folder.parent/"main-live-verified.json").read_text())["sha"],
     project="gruai",reference="SQLite",matched=results["matrixone"],candidate_patch_sha256=candidate["after_patch_sha256"],
     original_largest_accepted_value_bytes=65522,original_first_rejected_value_bytes=65523,
     concurrent_migration_processes=2,original_existing_event_preserved=True))
