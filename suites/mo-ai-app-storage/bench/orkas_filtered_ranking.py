"""Compare Orkas's filtered L2 retrieval with sqlite-vec and all eligible vectors."""
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
from app_sweep import create
from component_trial import dump
from workload_metadata import snapshot

root=Path(__file__).resolve().parents[1]
stage=sys.argv[1]
out=root/"results"/stage
out.mkdir()
live=json.loads((out.parent/"main-live-verified.json").read_text())
assert stage.startswith("sweep_orkas_filters_"+live["sha"][:8]+"_")
kit=root/"npm-orkas"
source=root/"sources/orkas/src/main/features"
digests={}
for f in ("vec_store.ts","matrixone_vec_store.ts"):
    code=(source/f).read_bytes()
    assert (kit/f).read_bytes()==code
    digests[f]=hashlib.sha256(code).hexdigest()
script=kit/(stage+".ts")
shutil.copyfile(root/"bench/orkas-filter-ranking.ts",script)
with (out.parent/".measurement-window.lock").open("a") as gate:
    fcntl.flock(gate,fcntl.LOCK_EX)
    create(stage)
    snapshot("orkas",out,"Filtered 512-dimensional vector searches after reopening a library with 513 chunks")
    cases={}
    for backend in ("sqlite","matrixone"):
        env=dict(os.environ,NODE_PATH=os.pathsep.join(str(root/k/"node_modules") for k in ("npm-agentsbuilder","npm-ogam")))
        env.pop("ORKAS_VECTOR_MATRIXONE_URL",None)
        if backend=="matrixone":env["ORKAS_VECTOR_MATRIXONE_URL"]="mysql://root:111@127.0.0.1:16001/"+stage
        for phase in ("write","cold"):
            with (out/(backend+"-"+phase+".log")).open("xb") as log:
                subprocess.run([root/"npm-vane/node_modules/.bin/tsx",script,phase,out/backend,out/(backend+".json")],
                    cwd=kit,env=env,check=True,stdout=log,stderr=subprocess.STDOUT,timeout=240)
        cases[backend]=json.loads((out/(backend+".json")).read_text())
oracle={"unfiltered":list(range(1,6)),"directory":list(range(510,515)),"kind":list(range(510,515)),
        "file":[510,511],"joint":[512,513,514],"missing":[]}
stats={}
for backend,case in cases.items():
    assert case["chunks"]==513
    stats[backend]={}
    for name,results in case["rankings"].items():
        ids=[int(r["title"].removeprefix("chunk-")) for r in results]
        expected=oracle[name]
        assert ids==[i for i in expected if i in ids] and len(set(ids))==len(ids)
        for ident,r in zip(ids,results):
            assert math.isclose(r["distance"],ident/1024,abs_tol=1e-6)
            assert math.isclose(r["score"],1-(ident/1024)**2/2,abs_tol=1e-6)
        if backend=="matrixone" or name in {"unfiltered","file","joint","missing"}:assert ids==expected,(backend,name,ids)
        stats[backend][name]=dict(expected=len(expected),returned=len(ids),recall=(len(ids)/len(expected) if expected else None))
dump(out/"verified.json",dict(build=live["sha"],binary_sha256=live["binary_sha256"],app_source_sha256=digests,
     dimension=512,retained_chunks_per_backend=513,oracle=oracle,results=stats,
     reference="Upstream sqlite-vec search selects nearest candidates before applying file, kind and directory filters."))
