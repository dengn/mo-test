"""Recover the acknowledged large report through EverOS and validate latest-completed semantics."""
import asyncio
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"results"
FIX=OUT/"everos-latest-completed"
RANKS={"first":"b", "other":"d", "failedonly":None, "missing":None}

def dump(p,x):
    p.write_text(json.dumps(x,ensure_ascii=False,indent=2))

async def child(src,case,name,mode):
    sys.path.insert(0,str(src/"src"))
    from everos.config import SqliteSettings
    from everos.infra.persistence.memory_root import MemoryRoot
    from everos.infra.persistence.sqlite.sqlite_manager import SqliteDatabase
    from everos.infra.persistence.sqlite.repositories import SqliteRepos
    from everos.infra.persistence.sqlite._repos import reflection_report as repo_module
    from everos.infra.persistence.sqlite._tables import ReflectionReport
    from sqlalchemy import event
    from sqlalchemy.engine import Engine
    from payload_fixture import material
    assert Path(repo_module.__file__).resolve().is_relative_to(src.resolve())
    statements=[]
    @event.listens_for(Engine,"before_cursor_execute")
    def trace(conn,cursor,query,params,ctx,many):
        if "SELECT" in query.upper() and "reflection_report" in query and "ORDER BY" in query:
            statements.append(query)
    native=mode not in {"reference","reference-read"}
    if native:os.environ["EVEROS_REFLECTION_MATRIXONE_URL"]="mysql+asyncmy://root:111@127.0.0.1:16001/"+name
    else:os.environ.pop("EVEROS_REFLECTION_MATRIXONE_URL",None)
    db=SqliteDatabase(MemoryRoot(case/("aux-"+name)),SqliteSettings())
    repo=SqliteRepos.over(db).reflection_report
    result={"source":str(src.resolve()),"module":str(repo_module.__file__),"pid":os.getpid(),"database":name}
    try:
        if mode in {"before","recover"}:
            try:
                report=await repo.get_latest_for_cluster("c0")
            except Exception as exc:
                err=str(getattr(exc,"orig",exc))
                assert mode=="before" and "3015" in err and "top spill disk budget exceeded" in err,err
                result["error"]=err[:500]
            else:
                assert report.id=="0" and report.source_count==1 and report.merged_entry_id=="output0"
                items=json.loads(report.source_members)
                assert len(items)==1 and items[0]["member_type"]=="episode"
                payload=items[0]["member_id"]
                assert payload==material(1<<24)
                result.update(bytes=len(payload.encode()),sha256=hashlib.sha256(payload.encode()).hexdigest())
        elif mode in {"reference","native"}:
            await db.create_schema()
            for id_,cluster,status,order in (("d","other","completed",6),("b","first","completed",4),("a","first","completed",2),
                                               ("c","first","failed",8),("e","failedonly","failed",9)):
                await repo.create(ReflectionReport(id=id_,cluster_id=cluster,owner_id="u",mode="init",source_members="[]",
                    source_count=0,merged_entry_id="m"+id_,deprecated_fact_count=0,status=status,
                    created_at=datetime.datetime(2026,1,order,tzinfo=datetime.timezone.utc)))
        else:
            observed={}
            for cluster,wanted in RANKS.items():
                row=await repo.get_latest_for_cluster(cluster)
                observed[cluster]=row.id if row else None
                if row:assert row.status=="completed" and row.merged_entry_id=="m"+row.id
            assert observed==RANKS,observed
            result["observed"]=observed
    finally:await db.dispose()
    result["observed_selects"]=list(dict.fromkeys(statements))
    dump(case/(mode+".json"),result)

def main(stage):
    from app_sweep import create
    from load_environment import sample
    att=json.loads((OUT/"main-live-verified.json").read_text())
    assert stage.startswith("sweep_everos_rank_"+att["sha"][:8]+"_")
    case=OUT/stage
    case.mkdir()
    previous=OUT/("sweep_size_everos_"+att["sha"][:8]+"_16777216")/"payload.json"
    original=json.loads(previous.read_text())
    assert original["write_ack"] and not original["cold_verified"] and "top spill disk budget exceeded" in original["error"]
    old=ROOT/"sources/everos-large-records";new=ROOT/"sources/everos-latest-completed"
    env=dict(os.environ,OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1")
    with (OUT/".measurement-window.lock").open("a") as gate:
        fcntl.flock(gate,fcntl.LOCK_EX)
        dump(case/"environment.json",sample(case))
        create(stage)
        for mode,source,database in (("before",old,previous.parent.name),("recover",new,previous.parent.name),
            ("reference",old,stage+"_ref"),("reference-read",old,stage+"_ref"),("native",new,stage),("native-read",new,stage)):
            with (case/(mode+".log")).open("w") as log:
                subprocess.run(
                    [ROOT/"everos-venv/bin/python",__file__,"child",source,case,database,mode],env=env,
                    check=True,stdout=log,stderr=subprocess.STDOUT,timeout=90)
        recovered=json.loads((case/"recover.json").read_text())
        assert recovered["sha256"]==original["sha256"] and recovered["bytes"]==original["bytes"]
        assert json.loads((case/"reference-read.json").read_text())["observed"]==json.loads((case/"native-read.json").read_text())["observed"]==RANKS
        dump(case/"verified.json",dict(build=att["sha"],binary_sha256=att["binary_sha256"],project="everos",
             candidate_sha256=hashlib.sha256((FIX/"candidate.patch").read_bytes()).hexdigest(),
             origin=str(previous.relative_to(ROOT)),read_only_recovery=True,retained_original_bytes=recovered["bytes"],
             retained_sha256=recovered["sha256"],original_status=original["error"][:250],latest_completed=RANKS,
             changed_sql=recovered["observed_selects"],latest_source=str(new.resolve())))
if __name__=="__main__":
    if sys.argv[1]=="child":
        _,_,src,folder,database,mode=sys.argv
        asyncio.run(child(Path(src),Path(folder),database,mode))
    else:main(sys.argv[1])
