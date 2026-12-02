import asyncio
import json
import os
import sys
import time

import numpy as np
import pymysql

from lightrag_vectors import R,make,records,vector
from lightrag.kg.shared_storage import initialize_share_data

async def run(name):
    assert name.startswith("rag_main_") and name.replace("_","").isalnum()
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as db,db.cursor() as c:c.execute(f"CREATE DATABASE `{name}`")
    os.environ["MATRIXONE_VECTOR_URL"]=f"mysql+pymysql://root:111@127.0.0.1:16001/{name}"
    out=R/"results"/name;out.mkdir();initialize_share_data()
    s=make("MatrixOneVectorStorage",out);await s.initialize()
    count=0;levels=[];phases=[];closed=None
    for target in (1000,10000,50000,250000,1000000):
        start=time.monotonic()
        while count<target and time.monotonic()-start<45:
            end=min(count+256,target)
            await s.upsert(records(count,end));count=end
        load_s=time.monotonic()-start
        assert await s.get_exact_count()==count
        # Use the exact float32 values of every input for the independent oracle.
        mat=np.stack([vector(f"测试 sentence {i}") for i in range(count)])
        mat/=np.linalg.norm(mat,axis=1,keepdims=True)
        truth=[]
        for i in range(24):
            q=vector(f"heldout {i}");q/=np.linalg.norm(q)
            scores=mat@q
            idx=np.argsort(-scores,kind="stable")[:10]
            truth.append(([f"d{j:08}" for j in idx],scores[idx].tolist(),q.tolist()))
        async def compare(i):
            ids,scores,q=truth[i%24]
            hits=await s.query("",10,query_embedding=q)
            assert [h["id"] for h in hits]==ids
            assert np.allclose([h["distance"] for h in hits],scores,atol=2e-6)
            assert all(h["meta"]["rank"]==int(h["id"][1:]) for h in hits)
        t=time.monotonic()
        for i in range(24):await compare(i)
        levels.append(dict(target=target,retained=count,bulk_application_seconds=load_s,independent_top10_queries=24,check_seconds=time.monotonic()-t))
        (out/"levels.json").write_text(json.dumps(levels,indent=2))
        if count<target or levels[-1]["check_seconds"]>=15:
            closed="45s ingestion level" if count<target else "15s full query verification";break
    seq=0
    best=0;stalled=0
    for width in (1,4,8,16,32,64,128):
        elapsed=[];errors=[]
        start=time.monotonic()
        async def worker():
            nonlocal seq
            while time.monotonic()-start<5:
                i=seq;seq+=1;t=time.monotonic()
                try:await compare(i)
                except Exception as exc:errors.append(repr(exc));return
                elapsed.append(time.monotonic()-t)
        await asyncio.gather(*(worker() for _ in range(width)))
        sec=time.monotonic()-start;rate=len(elapsed)/sec
        stalled=stalled+1 if width>=16 and rate<=best*1.05 else 0;best=max(rate,best)
        row=dict(clients=width,verified_top10=len(elapsed),errors=len(errors),example=errors[:1],qps=rate,elapsed=sec,p95_ms=float(np.percentile(elapsed,95)*1000) if elapsed else None)
        phases.append(row);(out/"phases.json").write_text(json.dumps(phases,indent=2))
        if errors or stalled>=2:break
    await s.finalize();s=make("MatrixOneVectorStorage",out);await s.initialize()
    assert await s.get_exact_count()==count
    for i in range(24):await compare(i)
    (out/"cold.json").write_text(json.dumps(dict(rows=count,cold_top10=24,boundary=closed,first_key=truth[0][0])))
    await s.finalize()

if __name__=="__main__":asyncio.run(run(sys.argv[1]))
