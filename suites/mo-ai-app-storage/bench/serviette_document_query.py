"""Compare document retrieval, catalog limits and chunk text on DuckDB and both native adapters."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from component_trial import dump
from payload_fixture import material

ROOT = Path(__file__).resolve().parents[1]
SIZES = (65535, 65536, 1048576)
DOCUMENTS = [
    ("lower", {"path":"File", "id":"shadow"}, [1.,0.,0.]),
    ("upper", {"path":"FILE"}, [0.,1.,0.]),
    ("unicode", {"id":"资料's"}, [0.,0.,1.]),
    ("fallback", {"path":None, "id":"secondary"}, [1.,1.,0.]),
    ("literal", {"name":"null"}, [1.,0.,1.]),
    ("missing", {"extra":1}, [0.,1.,1.]),
    ("second", {"path":"File"}, [1.,1.,1.]),
]


async def child(phase, label, folder, database):
    import duckdb
    sys.path.insert(0,os.environ["SERVIETTE_SOURCE"])
    from serviette.config.schema import load_config_dict
    from serviette.server.accessors import build_accessor

    is_duck = label == "duckdb"
    local = folder/"reference.duckdb"
    options = dict(type="duckdb",path=str(local)) if is_duck else dict(type="matrixone",
        connection_string="mysql+pymysql://root:111@127.0.0.1:16001/"+database,embedding_dimension=3)
    config=load_config_dict({"vector_db":dict(options,hybrid=True,hybrid_max_chunks=2)})
    repo=build_accessor(config.vector_db)
    if phase=="write":
        if is_duck:
            db=duckdb.connect(str(local))
            db.execute("CREATE TABLE serviette_embeddings(chunk_id VARCHAR PRIMARY KEY, text VARCHAR, metadata VARCHAR, embedding DOUBLE[])")
        else:
            repo.prepare()
        def insert(key,body,meta,vector):
            meta=dict(meta,seen_at=42)
            if is_duck:
                db.execute("INSERT INTO serviette_embeddings VALUES (?,?,?,?)", [key,body,json.dumps(meta),vector])
            else:
                repo.apply_change(dict(chunk_id=key,text=body,metadata=meta,embedding=vector),True)
        for key,meta,vector in DOCUMENTS:
            insert(key,"chunk "+key,meta,vector)
        if is_duck:db.close()
        await repo.close()
        return
    if phase=="width":
        if is_duck:
            db=duckdb.connect(str(local))
        else:
            repo.prepare()
            repo.prepare()
        attempts=[]
        for size in SIZES:
            body=material(size)
            key="large-"+str(size)
            meta={"path":key,"seen_at":45}
            result=dict(bytes=size,sha256=hashlib.sha256(body.encode()).hexdigest())
            try:
                if is_duck:
                    db.execute("INSERT INTO serviette_embeddings VALUES (?,?,?,?)",[key,body,json.dumps(meta),[1.,2.,0.]])
                else:
                    repo.apply_change(dict(chunk_id=key,text=body,metadata=meta,embedding=[1.,2.,0.]),True)
            except Exception as exc:
                from sqlalchemy.exc import SQLAlchemyError
                if not isinstance(exc,SQLAlchemyError):raise
                result["error"]=str(exc.orig)[:450]
            result["acknowledged"]="error" not in result
            attempts.append(result)
        if is_duck:db.close()
        dump(folder/(label+"-width.json"),attempts)
        await repo.close()
        return
    assert phase=="cold"
    returned_rows=[]
    if not is_duck:
        query=repo._rows
        def observe(sql,args=()):
            result=query(sql,args)
            returned_rows.append(len(result))
            return result
        repo._rows=observe
    checks={}
    for doc,want in [("File",["lower","second"]),("FILE",["upper"]),("资料's",["unicode"]),("secondary",["fallback"]),("null",["literal"]),("shadow",[])]:
        hits=await repo.document_chunks(doc,with_embeddings=True)
        found=sorted([[h["text"],h["embedding"]] for h in hits])
        assert found==sorted([["chunk "+key,vector] for key,_,vector in DOCUMENTS if key in want]),(label,doc,[(t,len(v)) for t,v in found])
        checks[doc]=found
    transmitted=list(returned_rows)
    widths=json.loads((folder/(label+"-width.json")).read_text())
    for attempt in widths:
        rows=await repo.document_chunks("large-"+str(attempt["bytes"]))
        if attempt["acknowledged"]:
            row,=rows
            assert hashlib.sha256(row["text"].encode()).hexdigest()==attempt["sha256"]
        else:assert not rows
    try:
        stats=await repo.stats()
    except RuntimeError as exc:
        if label!="old" or "too large" not in str(exc):raise
        stats=dict(error=str(exc))
    await repo.close()
    dump(folder/(label+"-cold.json"),dict(documents=checks,rows_returned_from_db=transmitted,stats=stats,
         retained_sizes=[r["bytes"] for r in widths if r["acknowledged"]]))


def main(stage):
    from app_sweep import create
    from measurement_window import MeasurementWindow
    from workload_metadata import snapshot

    out=ROOT/"results";folder=out/stage;folder.mkdir()
    window=MeasurementWindow(folder)
    build=json.loads((out/"main-live-verified.json").read_text())
    assert stage.startswith("sweep_serviette_document_query_"+build["sha"][:8]+"_")
    snapshot("serviette",folder,"per-document retrieval and chunk size before and after source change")
    original=ROOT.parent/"sources/serviette"
    candidate=ROOT/"sources/serviette-document-query"
    for label in ("duckdb","old","fresh","upgrade"):
        db=stage+"_"+label
        if label!="duckdb":create(db)
        for phase in ("write","width","cold"):
            source=original if label in ("duckdb","old") or (label=="upgrade" and phase=="write") else candidate
            env=dict(os.environ,SERVIETTE_SOURCE=str(source),OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1")
            with (folder/(label+"-"+phase+".log")).open("xb") as log:
                subprocess.run([ROOT/"serviette-venv/bin/python",Path(__file__),phase,label,folder,db],
                    cwd=source,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=120,check=True)
    records={label:json.loads((folder/(label+"-cold.json")).read_text()) for label in ("duckdb","old","fresh","upgrade")}
    stock,old,fresh,upgrade=records.values()
    assert stock["documents"]==old["documents"]==fresh["documents"]==upgrade["documents"]
    assert stock["retained_sizes"]==fresh["retained_sizes"]==upgrade["retained_sizes"]==list(SIZES)
    assert old["retained_sizes"]==[65535] and "error" in old["stats"]
    assert stock["stats"]==fresh["stats"]==upgrade["stats"]==dict(chunks=10,documents=8,last_indexed_at=45)
    assert fresh["rows_returned_from_db"]==upgrade["rows_returned_from_db"]==[2,1,1,1,1,0]
    assert old["rows_returned_from_db"]==[8]*6
    patch=subprocess.check_output(["git","-C",candidate,"diff","HEAD"])
    dump(folder/"verified.json",dict(build=build["sha"],binary_sha256=build["binary_sha256"],
         source_commit=subprocess.check_output(["git","-C",candidate,"rev-parse","HEAD"],text=True).strip(),
         candidate_sha256=hashlib.sha256(patch).hexdigest(),reference="DuckDB",repeated_prepare=True,
         old_fetch_rows=sum(old["rows_returned_from_db"]),revised_fetch_rows=sum(fresh["rows_returned_from_db"]),
         queries=6,old_stats_above_catalog_limit=old["stats"],new_stats=fresh["stats"],old_last_accepted=65535,
         old_first_rejected=65536,revised_retained_sizes=fresh["retained_sizes"]))
    window.done()


if __name__=="__main__":
    if len(sys.argv)==2:main(sys.argv[1])
    else:asyncio.run(child(sys.argv[1],sys.argv[2],Path(sys.argv[3]),sys.argv[4]))
