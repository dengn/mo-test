"""Check the corpus-wide retained-vector assertions against Serviette's original DuckDB accessor."""
import asyncio
import json
from pathlib import Path
import sys
import tempfile

from component_trial import dump
from serviette_retained_search import check_retained

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"sources/serviette"))
sys.path.append(str(ROOT/"serviette-venv/lib/python3.12/site-packages"))


def vector(i):
    bits=((i+2)*2654435761)&0xffffffff
    return [1.0 if bits & (1<<position) else -1.0 for position in range(32)]


def text(i):
    return f"条目{i}"


async def main():
    import duckdb
    from serviette.config.schema import load_config_dict
    from serviette.server.accessors import build_accessor
    with tempfile.TemporaryDirectory() as scratch:
        path=Path(scratch)/"reference.duckdb"
        ids=list(range(257))
        with duckdb.connect(str(path)) as db:
            db.execute("SET threads=1")
            db.execute("CREATE TABLE chunks(chunk_id VARCHAR PRIMARY KEY,text VARCHAR,metadata VARCHAR,embedding FLOAT[])")
            db.executemany("INSERT INTO chunks VALUES(?,?,?,?)",[(str(i),text(i),json.dumps({"path":f"文档{i}","seen_at":42}),vector(i)) for i in [-1,*ids]])
        cfg=load_config_dict({"vector_db":{"type":"duckdb","path":str(path),"table":"chunks","hybrid":True}}).vector_db
        repo=build_accessor(cfg)
        try:
            checked=await check_retained(repo,ids,vector,text)
            for i in [-1,0,256]:
                row,=await repo.document_chunks(f"文档{i}",with_embeddings=True)
                assert row=={"metadata":{"path":f"文档{i}","seen_at":42},"text":text(i),"embedding":vector(i)}
        finally:
            await repo.close()
    out=ROOT/"results/serviette-retained-corpus"
    out.mkdir(exist_ok=True)
    dump(out/"duckdb.json",dict(reference="upstream DuckDB accessor, new database connection",matched=checked))

if __name__=="__main__":asyncio.run(main())
