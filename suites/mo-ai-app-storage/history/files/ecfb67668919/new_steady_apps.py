"""Shared-tenant read, write and mixed workload adapters for newly ported applications."""
import asyncio
import os
from pathlib import Path

PROJECTS={"astrbot","lumina","memoryforge","semantica"}

async def build(project,name,out):
    root=Path(__file__).resolve().parents[1]
    url=f"matrixone+pymysql://root:111@127.0.0.1:16001/{name}"
    if project=="astrbot":
        os.environ["ASTRBOT_ROOT"]=str(out/"astrbot")
        from astrbot.core.db.matrixone_preferences import MatrixOnePreferences
        from astrbot.core.utils.shared_preferences import SharedPreferences
        def fresh():
            db=MatrixOnePreferences(url.replace("+pymysql","+asyncmy"))
            return db,SharedPreferences(db,json_storage_path=str(out/"pref.json"))
        client,prefs=fresh()
        async def write(i):
            await prefs.put_async("plugin",str(i),"layout",{"sequence":i,"name":"任务"})
        async def read(p,i):
            assert await p.get_async("plugin",str(i),"layout")=={"sequence":i,"name":"任务"}
        async def op(method,i):
            if method=="write":await write(i)
            else:await read(prefs,-1)
        async def cold(ids):
            await client.engine.dispose()
            db,reopened=fresh()
            try:
                for i in [-1,*ids]:await read(reopened,i)
            finally:
                await db.engine.dispose()
    else:
        import sys
        sys.path.insert(0,str(root/"sources"/project))
        if project=="lumina":
            os.environ.update(LUMINA_MATRIXONE_LEDGER_URL=url,LUMINA_DATA_DIR=str(out/"profile"))
            (out/"profile/memory").mkdir(parents=True)
            from core import idempotency
            from core.matrixone_idempotency import engine
            def put(i):
                idempotency.record(idempotency.make_request_id("local-draft",i),f"完成 {i}")
            def get(i):
                assert idempotency.check(idempotency.make_request_id("local-draft",i))==f"完成 {i}"
            def reconnect():
                engine(url).dispose()
                engine.cache_clear()
        elif project=="memoryforge":
            os.environ["AGENT_MEMORY_MATRIXONE_USAGE_URL"]=url
            from agent_runtime.product.usage_store import open_usage_store
            store=open_usage_store(None)
            def put(i):
                store.record_usage(tenant_id="bench",workspace_id="lab",user_id=str(i),agent_id="tester",model="local",input_tokens=3,output_tokens=7,status="success",month="2026-12")
            def get(i):
                assert store.get_month_usage(tenant_id="bench",workspace_id="lab",user_id=str(i),month="2026-12")==10
            def reconnect():
                nonlocal store
                store=open_usage_store(None)
        else:
            from semantica.semantic_extract.cache import ExtractionCache
            from semantica.semantic_extract.matrixone_cache import MatrixOneCacheBackend
            def fresh():
                backend=MatrixOneCacheBackend(url,max_size=1000000)
                return backend,ExtractionCache(backend=backend)
            backend,cache=fresh()
            def put(i):
                cache.set("entities",f"paper-{i}",[{"label":"地点","index":i}])
            def get(i):
                assert cache.get("entities",f"paper-{i}")==[{"label":"地点","index":i}]
            def reconnect():
                nonlocal backend,cache
                backend.close()
                backend,cache=fresh()
        async def op(method,i):
            if method=="write":await asyncio.to_thread(put,i)
            else:await asyncio.to_thread(get,-1)
        async def cold(ids):
            def verify():
                reconnect()
                for i in [-1,*ids]:get(i)
            await asyncio.to_thread(verify)
        async def write(i):await asyncio.to_thread(put,i)
    await write(-1)
    return op,cold
