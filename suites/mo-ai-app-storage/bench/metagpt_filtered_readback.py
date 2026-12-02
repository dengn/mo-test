"""Compare the filtered capacity verifier on fresh Chroma and MatrixOne application clients."""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from app_sweep import create
from component_trial import dump
from metagpt_skill_documents import open_store
from metagpt_volume_readback import reconcile
from workload_metadata import snapshot

ROOT=Path(__file__).resolve().parents[1]


def run_child(phase,backend,folder,scratch):
    store,client=open_store(ROOT/"sources/metagpt",scratch,folder.name,backend)
    ids=list(range(-1,256))
    if phase=="write":
        store.write([f"skill {i}" for i in ids],[{"name":str(i)} for i in ids],[str(i) for i in ids])
        if client is not None:client.persist()
    else:
        evidence=folder/backend
        evidence.mkdir()
        receipt=reconcile(store,ids,evidence,16)
        assert receipt["acknowledged_skills"]==256 and receipt["seed_checked"]
        dump(folder/(backend+"-readback.json"),receipt)
    if client is None:store.client.close()


def main(stage):
    out=ROOT/"results"
    att=json.loads((out/"main-live-verified.json").read_text());tag=att["sha"][:8]
    assert stage.startswith("sweep_metagpt_filtered_"+tag+"_")
    folder=out/stage;folder.mkdir()
    with (out/".measurement-window.lock").open("a") as gate,tempfile.TemporaryDirectory(prefix="metagpt-filtered-") as scratch:
        fcntl.flock(gate,fcntl.LOCK_EX)
        snapshot("metagpt",folder,"document-filtered ranked retrieval of every acknowledged key on both application backends")
        create(stage)
        env=dict(os.environ,OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",ANONYMIZED_TELEMETRY="False")
        for backend in ("chroma","matrixone"):
            for phase in ("write","read"):
                with (folder/(backend+"-"+phase+".log")).open("xb") as log:
                    subprocess.run([sys.executable, __file__,phase,backend,folder,scratch],env=env,cwd=ROOT,
                        stdout=log,stderr=subprocess.STDOUT,timeout=120,check=True)
    matrix=json.loads((folder/"matrixone-readback.json").read_text());assert matrix==json.loads((folder/"chroma-readback.json").read_text())
    dump(folder/"verified.json",dict(project="metagpt",build=att["sha"],binary_sha256=att["binary_sha256"],reference="Chroma",matched=matrix))


if __name__=="__main__":
    if len(sys.argv)==2:main(sys.argv[1])
    else:run_child(sys.argv[1],sys.argv[2],Path(sys.argv[3]),Path(sys.argv[4]))
