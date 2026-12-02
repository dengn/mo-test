import sys
import json
from pathlib import Path
from sqlalchemy.engine import make_url
REFERENCE_BACKEND="duckdb"

async def exercise(url,out,kind):
    """Serviette retrieval and document catalog use its configured accessor, compare hybrid retrieval and embeddings with DuckDB, and verify updated and retracted chunks after reopening. The indexer callback is exercised directly."""
    root=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root/"sources/serviette"))
    from serviette.config.schema import load_config_dict
    from serviette.server.accessors import build_accessor
    import duckdb
    db=make_url(url)
    path=str(out/"serviette.duckdb")
    config=dict(type="duckdb",path=path) if kind=="duckdb" else dict(type="matrixone",connection_string=db.set(drivername="mysql+pymysql").render_as_string(hide_password=False),embedding_dimension=3)
    cfg=load_config_dict({"vector_db":dict(config,hybrid=True)})
    engine=build_accessor(cfg.vector_db)
    rows=[dict(chunk_id=k,text=body,metadata=json.dumps({"path":doc,"seen_at":42},ensure_ascii=False),embedding=vec) for k,body,doc,vec in [("a","robot plan","报告",[1.,0.,0.]),("b","ocean report","海洋",[0.,1.,0.]),("c","energy report","报告",[0.,0.,1.]),("x","expired","old",[1.,1.,0.])]]
    if kind=="duckdb":
        with duckdb.connect(path) as ref:
            ref.execute('CREATE TABLE serviette_embeddings(chunk_id VARCHAR PRIMARY KEY, text VARCHAR, metadata VARCHAR, embedding DOUBLE[])')
            ref.executemany('INSERT INTO serviette_embeddings VALUES (?,?,?,?)',[list(row.values()) for row in rows])
            ref.execute("UPDATE serviette_embeddings SET text='robot 手册' WHERE chunk_id='a'")
            ref.execute("DELETE FROM serviette_embeddings WHERE chunk_id='x'")
    else:
        engine.prepare()
        for row in rows:engine.apply_change(row,True)
        engine.apply_change(dict(rows[0],text="robot 手册"),True)
        engine.apply_change(rows[-1],False)
    assert (await engine.retrieve([0.,1.,0.],1))[0]["text"]=="ocean report"
    await engine.close()
    engine=build_accessor(cfg.vector_db)
    try:
        stats=await engine.stats()
        assert stats=={"chunks":3,"documents":2,"last_indexed_at":42},stats
        catalog=sorted((r["id"],r["chunks"]) for r in await engine.list_documents())
        assert catalog==sorted([("报告",2),("海洋",1)])
        hits=await engine.retrieve_ex([1.,0.,0.],1,query_text="robot",with_embeddings=True)
        assert hits[0]["text"]=="robot 手册" and hits[0]["embedding"]==[1.,0.,0.]
        query=[0.2,0.9,0.4]
        norm=sum(x*x for x in query)**0.5
        ranking=await engine.retrieve_ex(query,3,with_embeddings=True)
        expected=[("ocean report",[0.,1.,0.],0.9),("energy report",[0.,0.,1.],0.4),("robot 手册",[1.,0.,0.],0.2)]
        for hit,(text,embedding,score) in zip(ranking,expected,strict=True):
            assert hit["text"]==text and hit["embedding"]==embedding and abs(hit["score"]-score/norm)<1e-5
        chunks=sorted(r["text"] for r in await engine.document_chunks("报告"))
        assert chunks==["energy report","robot 手册"]
        return dict(stats=stats,catalog=[list(row) for row in catalog],chunks=chunks,first=hits[0]["text"],cosine_top_three=[h["text"] for h in ranking])
    finally:
        await engine.close()
