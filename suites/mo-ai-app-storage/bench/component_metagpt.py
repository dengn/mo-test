import os
import sys
import types
from pathlib import Path
from sqlalchemy.engine import make_url

REFERENCE_BACKEND="chroma"

async def exercise(url, out, kind):
    """MetaGPT SkillManager's ChromaStore adds and deletes skills, ranks vectors and returns stored IDs, metadata and squared-L2 distances after reopening against embedded Chroma."""
    root=Path(__file__).resolve().parents[1]
    src=root/"sources/metagpt"
    sys.path.insert(0,str(src))
    name="metagpt.document_store"
    if name not in sys.modules:
        package=types.ModuleType(name)
        package.__path__=[str(src/"metagpt/document_store")]
        sys.modules[name]=package
    import chromadb
    from chromadb.config import Settings
    from metagpt.document_store.chromadb_store import ChromaStore
    def embedding(values):
        return [[float(value.count(word)) for word in ("robot","energy","ocean")] for value in values]
    setting="METAGPT_MATRIXONE_SKILLS_URL"
    old=os.environ.get(setting)
    try:
        def opened(create):
            if kind=="matrixone":
                os.environ[setting]=make_url(url).set(drivername="mysql+pymysql").render_as_string(hide_password=False)
                client=None
            else:
                os.environ.pop(setting,None)
                client=chromadb.Client(Settings(chroma_db_impl="duckdb+parquet",persist_directory=str(out/"metagpt-chroma"),anonymized_telemetry=False))
            return ChromaStore("skill_manager",get_or_create=not create,client=client,embedding_function=embedding)
        store=opened(True)
        store.write(["robot 工具","ocean 研究"],[{"name":"机器人"},{"name":"海洋"}],["r","o"])
        store.add("energy 分析",{"name":"能源"},"e")
        store.add("robot robot",{"name":"删除"},"removed")
        store.delete("removed")
        if kind=="matrixone":store.client.close()
        else:store.client.persist()
        store=opened(False)
        receipt=[]
        for word,ident in [("robot","r"),("ocean","o"),("energy","e")]:
            result=store.search(word,1)
            assert result["ids"]==[[ident]] and abs(result["distances"][0][0])<1e-7
            receipt.append([ident,result["documents"][0][0],result["metadatas"][0][0]])
        all_hits=store.search("robot",3)
        assert set(all_hits["ids"][0])=={"r","o","e"}
        distances=sorted(round(float(x),5) for x in all_hits["distances"][0])
        assert distances==[0,2,2],distances
        if kind=="matrixone":store.client.close()
        return [receipt,distances]
    finally:
        if old is None:os.environ.pop(setting,None)
        else:os.environ[setting]=old
