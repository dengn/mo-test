"""Compare descriptions, metadata and squared L2 on Chroma and legacy/fresh/upgraded MatrixOne skill stores."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types

from app_sweep import create
from component_trial import dump
from payload_fixture import material
from workload_metadata import snapshot

ROOT=Path(__file__).resolve().parents[1]
SIZES=(65535,65536,1048576)


from metagpt_volume_readback import skill_embeddings as embedding


def open_store(source,scratch,database,backend):
    import chromadb
    from chromadb.config import Settings
    sys.path.insert(0,str(source))
    pkg=types.ModuleType("metagpt.document_store")
    pkg.__path__=[str(source/"metagpt/document_store")]
    sys.modules["metagpt.document_store"]=pkg
    from metagpt.document_store.chromadb_store import ChromaStore
    if backend=="chroma":
        os.environ.pop("METAGPT_MATRIXONE_SKILLS_URL",None)
        client=chromadb.Client(Settings(chroma_db_impl="duckdb+parquet",persist_directory=str(scratch/"reference"),anonymized_telemetry=False))
    else:
        os.environ["METAGPT_MATRIXONE_SKILLS_URL"]="mysql+pymysql://root:111@127.0.0.1:16001/"+database
        client=None
    api=ChromaStore("skill_manager",get_or_create=True,client=client,embedding_function=embedding)
    return api,client


def child(source,scratch,database,backend,phase,case):
    import numpy as np
    api,client=open_store(source,scratch,database,backend)
    texts={size:material(size) for size in SIZES}
    if phase=="write":
        for size,doc in texts.items():
            key=str(size)
            try:
                api.add(doc,{"name":key,"desc":doc},key)
            except Exception as exc:
                if case!="legacy" or size<=65535 or "65535" not in str(exc):raise
            else:
                assert case!="legacy" or size<=65535
        if client is not None:client.persist()
        else:api.client.close()
        return {"write_attempts":len(texts)}
    ids=[65535] if case in ("inherited","legacy") else list(SIZES)
    result={}
    for size in ids:
        doc=texts[size]
        hits=api.search(doc,1)
        assert hits["ids"]==[[str(size)]] and hits["distances"][0][0]<=1e-10
        assert hits["documents"]==[[doc]] and hits["metadatas"]==[[{"name":str(size),"desc":doc}]]
        result[str(size)]=hashlib.sha256(hits["documents"][0][0].encode()).hexdigest()
    probe="rank similar skills by their usage 🪶"
    q=np.array(embedding([probe])[0],dtype=np.float64)
    diff={str(i):float(np.square(q-np.array(embedding([texts[i]])[0],dtype=np.float64)).sum()) for i in ids}
    expected=sorted(diff,key=diff.get)
    hits=api.search(probe,len(ids))
    assert hits["ids"]==[expected]
    for key,dist in zip(hits["ids"][0],hits["distances"][0],strict=True):
        assert abs(diff[key]-dist)<0.001,(key,diff[key],dist)
    if client is None:
        with api.client.engine.connect() as db:
            rows=db.exec_driver_sql(f"SHOW COLUMNS FROM {api.client.table}").mappings()
            result["column_type"]=next(r["Type"] for r in rows if r["Field"]=="document")
            count=db.exec_driver_sql(f"SELECT COUNT(*) FROM {api.client.table}").scalar_one()
            assert count==len(ids)
        api.client.close()
    result["nearest_ids"]=expected
    result["expected_d2"]=diff
    return result


def main(stage):
    out=ROOT/"results"
    att=json.loads((out/"main-live-verified.json").read_text())
    assert stage.startswith("sweep_metagpt_documents_"+att["sha"][:8]+"_")
    folder=out/stage;folder.mkdir()
    snapshot("metagpt",folder,"Chroma skill descriptions, 384-dimensional squared L2 and upgrade from the prior adapter")
    old=ROOT.parent/"sources/metagpt";new=ROOT/"sources/metagpt-skill-documents"
    with (out/".measurement-window.lock").open("a") as gate,tempfile.TemporaryDirectory(prefix="skill-docs-") as tmp:
        fcntl.flock(gate,fcntl.LOCK_EX)
        legacy=stage+"_legacy"
        create(legacy);create(stage)
        def run(source,db,backend,phase,case):
            label=backend+"-"+phase+"-"+case
            output=folder/(label+".json")
            env=dict(os.environ,OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",ANONYMIZED_TELEMETRY="False")
            with (folder/(label+".log")).open("wb") as f:
                subprocess.run([sys.executable,__file__,str(source),tmp,db,backend,phase,case,str(output)],env=env,cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=150)
            return json.loads(output.read_text())
        run(old,stage,"chroma","write","reference")
        reference=run(old,stage,"chroma","read","reference")
        run(old,legacy,"matrixone","write","legacy")
        original=run(old,legacy,"matrixone","read","legacy")
        assert original.pop("column_type").lower()=="text"
        inherited=run(new,legacy,"matrixone","read","inherited")
        assert inherited.pop("column_type").lower()=="longtext" and inherited==original
        for label,db in (("upgraded",legacy),("new",stage)):
            run(new,db,"matrixone","write",label)
            after=run(new,db,"matrixone","read",label)
            assert after.pop("column_type").lower()=="longtext" and after==reference
    change=out/"metagpt-skill-documents"
    dump(folder/"verified.json",dict(project="metagpt",build=att["sha"],binary_sha256=att["binary_sha256"],
        dimensions=384,metric="squared L2",reference="embedded upstream Chroma and independent NumPy float64",matched=reference,
        old_last_accepted_bytes=65535,fresh_and_upgraded_verified_bytes=1048576,
        baseline_patch=hashlib.sha256((change/"baseline.patch").read_bytes()).hexdigest(),
        candidate_patch=hashlib.sha256((change/"candidate.patch").read_bytes()).hexdigest()))


if __name__=="__main__":
    if len(sys.argv)==2:main(sys.argv[1])
    else:
        source,tmp,db,backend,phase,case,path=sys.argv[1:]
        dump(Path(path),child(Path(source),Path(tmp),db,backend,phase,case))
