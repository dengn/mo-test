"""Exercise Serviette's native cosine search at different widths, corpus sizes and concurrency."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time

from component_trial import dump
from resources import resource_limit

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"sources/serviette"))
sys.path.append(str(ROOT/"serviette-venv/lib/python3.12/site-packages"))


async def run(stage,smoke):
    import duckdb
    import numpy as np
    from app_sweep import create
    from load_environment import sample
    from measurement_window import MeasurementWindow
    from serviette.config.schema import load_config_dict
    from serviette.server.accessors import build_accessor
    from workload_metadata import snapshot

    att=json.loads((ROOT/"results/main-live-verified.json").read_text())
    assert stage.startswith("sweep_serviette_vector_"+("smoke_" if smoke else "recall_")+att["sha"][:8]+"_")
    folder=ROOT/"results"/stage
    folder.mkdir()
    window=MeasurementWindow(folder)
    create(stage)
    snapshot("serviette",folder,"cosine top-k compared with an exhaustive NumPy oracle and upstream DuckDB")
    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(max_workers=128))
    results=[]
    dimensions=(32,) if smoke else (384,1536)
    targets=(32,) if smoke else (64,512,4096)
    for dimension in dimensions:
        table="vectors_"+str(dimension)
        url="mysql+pymysql://root:111@127.0.0.1:16001/"+stage
        native_config=load_config_dict({"vector_db":dict(type="matrixone",connection_string=url,
                table=table,embedding_dimension=dimension)}).vector_db
        ref_path=folder/(table+".duckdb")
        duck_config=load_config_dict({"vector_db":dict(type="duckdb",path=str(ref_path),table=table)}).vector_db
        native=build_accessor(native_config)
        native.prepare()
        reference=build_accessor(duck_config)
        generator=np.random.default_rng(20261202+dimension)
        vectors=generator.normal(size=(max(targets),dimension)).astype("float32")
        queries=generator.normal(size=(16,dimension)).astype("float32")
        normalized=vectors.astype("float64")
        normalized/=np.linalg.norm(normalized,axis=1)[:,None]
        query64=queries.astype("float64")
        query64/=np.linalg.norm(query64,axis=1)[:,None]
        expected_scores=query64@normalized.T
        with duckdb.connect(str(ref_path)) as db:
            db.execute(f"CREATE TABLE {table}(chunk_id VARCHAR PRIMARY KEY, text VARCHAR, metadata VARCHAR, embedding FLOAT[])")
        previous=0
        for count in targets:
            if resource_limit(folder):raise RuntimeError(resource_limit(folder))
            def row(i):
                return dict(chunk_id=str(i),text=f"chunk {i}",metadata={"path":f"source-{i%32}","id":str(i)},
                            embedding=vectors[i].tolist())
            begin=time.monotonic()
            for start in range(previous,count,8):
                rows=[row(i) for i in range(start,min(count,start+8))]
                await asyncio.gather(*(asyncio.to_thread(native.apply_change,r,True) for r in rows))
            write_time=time.monotonic()-begin
            with duckdb.connect(str(ref_path)) as db:
                db.execute("SET threads=1")
                for start in range(previous,count,64):
                    rows=[row(i) for i in range(start,min(count,start+64))]
                    db.executemany(f"INSERT INTO {table} VALUES(?,?,?,?)",[(r["chunk_id"],r["text"],json.dumps(r["metadata"]),r["embedding"]) for r in rows])
            previous=count
            expected=np.argsort(-expected_scores[:,:count],axis=1)
            def verify(hits,q,k):
                actual=[int(h["metadata"]["id"]) for h in hits]
                want=expected[q,:k].tolist()
                assert len(actual)==k and len(set(actual))==k
                for h,i in zip(hits,actual,strict=True):
                    assert h["text"]=="chunk "+str(i) and abs(float(h["score"])-float(expected_scores[q,i]))<2e-5
                diffs=[abs(float(expected_scores[q,a]-expected_scores[q,b])) for a,b in zip(actual,want)]
                assert max(diffs)<2e-5,(dimension,count,q,k,actual,want)
                return len(set(actual)&set(want))/k
            checks=[]
            sizes=(1,10,min(50,count))
            for q in range(4):
                for k in sizes:
                    hits=await reference.retrieve(queries[q].tolist(),k)
                    checks.append(dict(query=q,k=k,duckdb_recall=verify(hits,q,k),
                         expected=expected[q,:k].tolist(),duckdb=[int(h["metadata"]["id"]) for h in hits]))
            levels=[]
            peak=0
            for width in ((1,4) if smoke else (1,4,16,64,128)):
                totals=[]
                failures=[]
                latencies=[]
                before=sample(folder)
                # Each scheduled request has its own validated top-k result and elapsed time.
                async def lookup(index):
                    q=index%len(queries);k=sizes[(index//len(queries)+index)%len(sizes)]
                    t=time.monotonic()
                    try:
                        hits=await native.retrieve(queries[q].tolist(),k)
                        recall=verify(hits,q,k)
                    except (AssertionError,ValueError,KeyError):raise
                    except Exception as exc:
                        failures.append(dict(query=q,k=k,error=str(exc)[:400]))
                    else:
                        totals.append(recall)
                    finally:latencies.append(time.monotonic()-t)
                start=time.monotonic()
                offset=0
                while offset<width or time.monotonic()-start<(0 if smoke else 3):
                    await asyncio.gather(*(lookup(i) for i in range(offset,offset+width)))
                    offset+=width
                    if failures:break
                duration=time.monotonic()-start
                rate=len(totals)/duration
                boundary=("application or database read error" if failures else
                    "throughput below 90 percent of lower-concurrency peak" if width>=64 and rate<peak*.9 else
                    "configured concurrency ceiling" if width==(4 if smoke else 128) else None)
                levels.append(dict(clients=width,requests=offset,success=len(totals),errors=failures,
                    minimum_recall=min(totals,default=None),mean_recall=sum(totals)/len(totals) if totals else None,
                    operations_s=rate,p95_ms=1000*sorted(latencies)[math.ceil(.95*len(latencies))-1],boundary=boundary,
                    environment_before=before,environment_after=sample(folder)))
                peak=max(rate,peak)
                dump(folder/(table+"-"+str(count)+"-levels.json"),levels)
                if boundary:break
            results.append(dict(dimension=dimension,corpus=count,new_records=count-(targets[targets.index(count)-1] if targets.index(count) else 0),
                native_write_seconds=write_time,duckdb_checks=checks,levels=levels))
            dump(folder/"rungs.json",results)
        await native.close()
        reopened=build_accessor(native_config)
        digest=hashlib.sha256()
        found=set()
        for group in range(32):
            hits=await reopened.document_chunks("source-"+str(group),with_embeddings=True)
            for hit in sorted(hits,key=lambda h:int(h["metadata"]["id"])):
                i=int(hit["metadata"]["id"])
                assert i%32==group and i not in found and hit["text"]==f"chunk {i}"
                got=np.array(hit["embedding"],dtype="float32")
                assert np.array_equal(got,vectors[i]),(dimension,i)
                found.add(i);digest.update(str(i).encode()+b"\0"+got.tobytes())
        assert found==set(range(previous))
        dump(folder/(table+"-cold.json"),dict(reconciled=len(found),dimension=dimension,sha256=digest.hexdigest()))
        await reopened.close()
        await reference.close()
    dump(folder/"verified.json",dict(build=att["sha"],binary_sha256=att["binary_sha256"],dimensions=dimensions,capacities=targets,
         query_definition="16 deterministic Gaussian queries per dimension; no external provider",
         reference="exhaustive NumPy float64 cosine and upstream DuckDB accessor",cold_vectors_per_dimension=max(targets),
         minimum_recall=min(l["minimum_recall"] for r in results for l in r["levels"] if l["minimum_recall"] is not None),
         application_requests=sum(l["requests"] for r in results for l in r["levels"]),
         application_read_errors=sum(len(l["errors"]) for r in results for l in r["levels"])))
    window.done()


if __name__=="__main__":
    asyncio.run(run(sys.argv[1],"--smoke" in sys.argv[2:]))
