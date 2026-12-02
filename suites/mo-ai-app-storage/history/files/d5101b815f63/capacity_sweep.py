"""Grow retained business records in one database and reconcile acknowledged writes after reopening."""
import asyncio
import json
import os
import sys
import time
from pathlib import Path

from app_sweep import build_adapter, create
from component_trial import dump
from resources import resource_limit
from load_environment import sample

async def run(project, database):
    root=Path(__file__).resolve().parents[1]
    folder=root/"results"/database
    folder.mkdir()
    create(database)
    op,cold=await build_adapter(project,database,folder)
    ids=[]
    levels=[]
    boundary=None
    target=32
    with (folder/"writes.jsonl").open("x",buffering=1) as journal:
        while boundary is None:
            environment=sample(folder)
            start=time.monotonic()
            while len(ids)<target and boundary is None:
                boundary=resource_limit(folder)
                if boundary:break
                if time.monotonic()-start>=60:
                    boundary="60 second application insertion budget for this level"
                    break
                first=len(ids)
                work=list(range(first,min(first+8,target)))
                results=await asyncio.gather(*(op("write",i) for i in work),return_exceptions=True)
                for i,result in zip(work,results):
                    if isinstance(result,BaseException):
                        boundary="application or database error"
                        journal.write(json.dumps(["error",i,str(result)])+"\n")
                    else:
                        ids.append(i)
                        journal.write(json.dumps(["ack",i])+"\n")
            levels.append(dict(environment_before=environment,environment_after=sample(folder),target=target,acknowledged=len(ids),elapsed_s=time.monotonic()-start,boundary=boundary))
            dump(folder/"levels.json",levels)
            os.fsync(journal.fileno())
            target*=2
        await cold(ids)
    sha=json.loads((root/"results/main-live-verified.json").read_text())["sha"]
    dump(folder/"readback.json",dict(project=project,build=sha,verified_write_acks=len(ids),boundary=boundary,workers=8,levels=len(levels)))

if __name__=="__main__":asyncio.run(run(*sys.argv[1:]))
