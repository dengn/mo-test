"""Check real LightRAG backends and exact native cosine results against NumPy."""
import asyncio
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pymysql
from lightrag.kg.factory import get_storage_class
from lightrag.kg.shared_storage import initialize_share_data
from lightrag.utils import EmbeddingFunc

R=Path(__file__).resolve().parents[1]
DIM=128
def vector(text):
    seed=int.from_bytes(hashlib.sha256(text.encode()).digest()[:8],"little")
    return np.random.default_rng(seed).normal(size=DIM).astype("float32")

async def embed(texts, **kwargs):
    return np.stack([vector(s) for s in texts])

def make(name,out):
    func=EmbeddingFunc(embedding_dim=DIM,max_token_size=4096,func=embed,model_name="seeded-fixture")
    args=dict(namespace="chunks",workspace="vec_test",embedding_func=func,meta_fields={"content","src_id","tgt_id","meta"},global_config={"working_dir":str(out),"embedding_batch_num":64,"vector_db_storage_cls_kwargs":{"cosine_better_than_threshold":-1.0}})
    return get_storage_class(name)(**args)

def records(start,end):
    return {f"d{i:08}":{"content":f"测试 sentence {i}","meta":{"rank":i,"active":False,"missing":None},"src_id":str(i%13),"tgt_id":f"目标{i%17}"} for i in range(start,end)}

async def run(name):
    assert name.startswith("rag_main_") and name.replace("_","").isalnum()
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as db,db.cursor() as c:c.execute(f"CREATE DATABASE `{name}`")
    os.environ["MATRIXONE_VECTOR_URL"]=f"mysql+pymysql://root:111@127.0.0.1:16001/{name}"
    out=R/"results"/name;out.mkdir()
    (out/"vec_test").mkdir()
    initialize_share_data()
    control=make("NanoVectorDBStorage",out)
    native=make("MatrixOneVectorStorage",out)
    await control.initialize();await native.initialize()
    data=records(0,256);keys=list(data)
    for storage in (control,native):
        await storage.upsert(data);await storage.index_done_callback()
    mat=np.array([vector(v["content"]) for v in data.values()])
    normalized=mat/np.linalg.norm(mat,axis=1,keepdims=True)
    reports=[]
    for i in range(24):
        q=vector(f"question {i}")
        cosine=normalized@(q/np.linalg.norm(q))
        expected=[keys[k] for k in np.argsort(-cosine)[:8]]
        original=await control.query("ignored",8,query_embedding=q.tolist())
        mo=await native.query("ignored",8,query_embedding=q.tolist())
        assert expected==[r["id"] for r in original]==[r["id"] for r in mo],(i,expected,original,mo)
        for a,b in zip(original,mo):
            assert a["content"]==b["content"] and a["meta"]==b["meta"] and a["src_id"]==b["src_id"] and a["tgt_id"]==b["tgt_id"]
            assert abs(a["distance"]-b["distance"])<1e-5
        reports.append({"query":i,"ids":expected,"scores":[r["distance"] for r in mo]})
    # Replace, delete and reopen to check identity, tombstones, and metadata.
    change=records(333,334)["d00000333"]
    for storage in (control,native):
        await storage.upsert({keys[0]:change})
        await storage.delete([keys[1]])
        await storage.index_done_callback()
        assert (await storage.get_by_id(keys[0]))["meta"]==change["meta"]
        assert await storage.get_by_id(keys[1]) is None
    await native.finalize()
    native=make("MatrixOneVectorStorage",out);await native.initialize()
    restored=await native.get_vectors_by_ids([keys[0],keys[2]])
    assert np.allclose(restored[keys[0]],vector(change["content"]),rtol=1e-6,atol=1e-8)
    assert await native.get_exact_count()==255
    await native.finalize();await control.finalize()
    (out/"comparisons.json").write_text(json.dumps(reports))
if __name__=="__main__":asyncio.run(run(sys.argv[1]))
