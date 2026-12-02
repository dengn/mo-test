"""Check transaction rollback, existing chunk migration and native nearest neighbors against sqlite-vec."""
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
db=sys.argv[1]
folder=root/"results"/db
folder.mkdir()
create(db)
candidate=json.loads((folder.parent/"orkas-field-compatibility/candidate.json").read_text())
old,new=map(Path,(candidate["original_kit"],candidate["candidate_kit"]))
script=root.name+"-exact-chunk.ts"
for kit in (old,new):shutil.copyfile(root/"bench/orkas-field-case.ts",kit/script)
results={}
with tempfile.TemporaryDirectory(dir=folder) as tmp:
    for backend in ("sqlite","matrixone"):
        env=dict(os.environ,NODE_PATH=os.pathsep.join(str(root/k/"node_modules") for k in ("npm-agentsbuilder","npm-ogam")))
        env.pop("ORKAS_VECTOR_MATRIXONE_URL",None)
        if backend=="matrixone":env["ORKAS_VECTOR_MATRIXONE_URL"]="mysql://root:111@127.0.0.1:16001/"+db
        def call(kit,phase,key,size=None,required=True):
            job=subprocess.run([root/"npm-vane/node_modules/.bin/tsx",kit/script,phase,Path(tmp)/backend,key,
                    folder/f"{backend}-{key}.json"],cwd=kit,env=env,check=False,timeout=150,
                    input=material(size).encode() if size is not None else b"",stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            if required and job.returncode:
                (folder/f"{backend}-{key}-{phase}.log").write_bytes(job.stdout+job.stderr)
                raise RuntimeError(job.stderr.decode(errors="replace")[-1800:])
            return job
        call(old,"write","existing",65535)
        attempt=call(old,"write","existing",65536,False)
        if backend=="matrixone":
            assert attempt.returncode and b"65536" in attempt.stderr and b"65535" in attempt.stderr,attempt.stderr[:900]
            (folder/"old-limit.log").write_bytes(attempt.stderr)
            call(old,"read","existing")
            original=json.loads((folder/"matrixone-existing.json").read_text())
            assert original["sha256"]==hashlib.sha256(material(65535).encode()).hexdigest()
            dump(folder/"old-replacement-rollback.json",original)
            with ThreadPoolExecutor(2) as pool:
                for task in pool.map(lambda n:call(new,"open","schema-"+str(n)),(0,1)):task.check_returncode()
        else:
            attempt.check_returncode()
            call(old,"read","existing")
            accepted=json.loads((folder/"sqlite-existing.json").read_text())
            assert accepted["sha256"]==hashlib.sha256(material(65536).encode()).hexdigest()
            dump(folder/"sqlite-accepted-old-rejection.json",accepted)
            call(old,"write","existing",65535)
        rows={}
        for key,size in (("existing",65535),("wider",262144),("batch",None)):
            if key!="existing":call(new,"write",key,size)
            call(new,"read",key)
            result=json.loads((folder/f"{backend}-{key}.json").read_text())
            if size:assert result["sha256"]==hashlib.sha256(material(size).encode()).hexdigest()
            rows[key]=result
        results[backend]=rows
assert results["sqlite"]==results["matrixone"]
dump(folder/"verified.json",dict(build=json.loads((folder.parent/"main-live-verified.json").read_text())["sha"],
     project="orkas",candidate_patch_sha256=candidate["after_patch_sha256"],reference="SQLite with sqlite-vec",
     original_largest_value_bytes=65535,original_first_rejected_value_bytes=65536,original_replacement_rolled_back=True,
     concurrent_migration_processes=2,ordinary_library_chunk_chars=400,matched=results["matrixone"]))
