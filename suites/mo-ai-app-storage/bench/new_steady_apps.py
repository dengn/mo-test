"""Shared-tenant read, write and mixed workload adapters for newly ported applications."""
import asyncio
import json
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
            def tokens(i):return ((i+2)%23+1,(i+3)%19+1)
            def scope(i):return dict(tenant_id="bench",workspace_id="lab",user_id=str(i),month="2026-12")
            def put(i):
                inputs,outputs=tokens(i)
                event=store.record_usage(**scope(i),agent_id="tester",model="local",input_tokens=inputs,output_tokens=outputs,status="success")
                assert event.user_id==str(i) and event.total_tokens==inputs+outputs
            def get(i):
                assert store.get_month_usage(**scope(i))==sum(tokens(i))
            def verify_account(i):
                inputs,outputs=tokens(i)
                result,=store.list_usage_summary(**scope(i))
                assert (result.user_id,result.month,result.request_count,result.input_tokens,result.output_tokens,result.total_tokens)==(str(i),"2026-12",1,inputs,outputs,inputs+outputs)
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
            if project=="memoryforge":
                await asyncio.to_thread(reconnect)
                await asyncio.to_thread(verify_account,-1)
                for start in range(0,len(ids),8):
                    group=ids[start:start+8]
                    await asyncio.gather(*(asyncio.to_thread(verify_account,i) for i in group))
                    checked=start+len(group)
                    if checked%256==0 or checked==len(ids):
                        temp=out/"cold-progress.part"
                        temp.write_text(json.dumps(dict(checked=checked,expected=len(ids))))
                        temp.replace(out/"cold-progress.json")
                return
            def verify():
                reconnect()
                for i in [-1,*ids]:get(i)
            await asyncio.to_thread(verify)
        async def write(i):await asyncio.to_thread(put,i)
    if project=="astrbot":
        async def lookup(i):await read(prefs,i)
    else:
        async def lookup(i):await asyncio.to_thread(get,i)
    op.read_record=lookup
    await write(-1)
    return op,cold
