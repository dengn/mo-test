"""Common concurrency sweep; each adapter uses the project's public application interfaces."""
import asyncio
import concurrent.futures
import json
import math
import os
import sys
import time
from pathlib import Path
from load_environment import sample

import pymysql

ROOT=Path(__file__).resolve().parents[1]
def create(name):
    if not (name.startswith("sweep_") and name.replace("_","").isalnum()): raise ValueError(name)
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as db,db.cursor() as cur:
        cur.execute(f"CREATE DATABASE `{name}`")

async def build_adapter(project,name,out):
    uri=f"mysql+pymysql://root:111@127.0.0.1:16001/{name}"
    async_uri=f"matrixone+asyncmy://root:111@127.0.0.1:16001/{name}"
    def threaded(fn):
        async def call(*a):return await asyncio.to_thread(fn,*a)
        return call
    import foundation_steady
    if project in foundation_steady.PROJECTS:
        return await foundation_steady.build(project,name,out)
    import polyglot_steady
    if project in polyglot_steady.PROJECTS:
        return await polyglot_steady.build(project,name,out)
    import service_steady
    if project in service_steady.PROJECTS:
        return await service_steady.build(project,name,out)
    import retrieval_steady
    if project in retrieval_steady.PROJECTS:
        return await retrieval_steady.build(project,name,out)
    import application_steady
    if project in application_steady.PROJECTS:
        return await application_steady.build(project,name,out)
    import repository_steady
    if project in repository_steady.PROJECTS:
        return await repository_steady.build(project,name,out)
    import modern_steady
    if project in modern_steady.PROJECTS:
        return await modern_steady.build(project,name,out)
    import node_steady
    if project in node_steady.PROJECTS:
        return await node_steady.build(project,name,out)
    import remaining_steady
    if project in remaining_steady.PROJECTS:
        return await remaining_steady.build(project,name,out)
    import continued_steady
    if project in continued_steady.PROJECTS:
        return await continued_steady.build(project,name,out)
    from new_steady_apps import PROJECTS
    if project in PROJECTS:
        from new_steady_apps import build
        return await build(project,name,out)
    if project in ("llama","basic","graph","superagi"):
        from component_sweeps import build
        return await build(project,name,out)
    if project in ("qlib","agno"):
        from more_adapters import build
        return await build(project,name,out)
    if project=="dashboard":
        import optuna
        from optuna_dashboard_trial import open_app,rpc
        def storage():return optuna.storages.RDBStorage(uri.replace("mysql+","matrixone+"))
        s=storage(); server=open_app(s)
        sid=rpc(server,"/api/studies",{"study_name":"种子","directions":["minimize"]},"POST")[1]["study_summary"]["study_id"]
        def op(kind,i):
            if kind=="write":
                key=f"study-{i}"
                code,body=rpc(server,"/api/studies",{"study_name":key,"directions":["minimize"]},"POST")
                assert code==201 and body["study_summary"]["study_name"]==key
            else:
                code,_=rpc(server,f"/api/studies/{sid}")
                assert code==200
        def cold(ids):
            server.shutdown();server.server_close();s.remove_session();s.engine.dispose()
            new=storage();srv=open_app(new)
            try:
                recs=rpc(srv,"/api/studies")[1]["study_summaries"]
                assert {r["study_name"] for r in recs}=={"种子"}|{f"study-{i}" for i in ids}
            finally:srv.shutdown();srv.server_close();new.remove_session();new.engine.dispose()
        return threaded(op),threaded(cold)
    if project=="mlflow":
        from mlflow import MlflowClient
        from mlflow.entities import Metric,Param
        c=MlflowClient(tracking_uri=uri)
        eid=c.create_experiment("sweep",artifact_location=(out/"files").as_uri());seed=c.create_run(eid).info.run_id
        c.log_metric(seed,"value",1.5)
        receipts={}
        def op(kind,i):
            if kind=="write":
                run=c.create_run(eid,run_name=f"r{i}").info.run_id
                c.log_batch(run,metrics=[Metric("loss",i*.5,1700000000000+i,i)],params=[Param("label","你好🪶")])
                c.set_terminated(run); receipts[i]=run
            else:assert c.get_run(seed).data.metrics["value"]==1.5
        def cold(ids):
            other=MlflowClient(tracking_uri=uri)
            for i in ids:
                run=other.get_run(receipts[i])
                assert run.info.status=="FINISHED" and run.data.metrics["loss"]==i*.5 and run.data.params["label"]=="你好🪶"
            (out/"run-ids.json").write_text(json.dumps(receipts))
        return threaded(op),threaded(cold)
    if project=="chatterbot":
        from chatterbot import ChatBot
        from chatterbot.trainers import ListTrainer
        from chatterbot.conversation import Statement
        opts=dict(database_uri=uri.replace("mysql+","matrixone+"),read_only=True,logic_adapters=["chatterbot.logic.BestMatch"])
        bot=ChatBot("bench",**opts)
        ListTrainer(bot,show_training_progress=False).train(["Where is our meeting?","In the library."])
        def op(kind,i):
            if kind=="write":
                bot.storage.create(text=f"record-{i}",search_text=f"record-{i}",conversation="sweep")
            else:assert str(bot.get_response("Where is our meeting?"))=="In the library."
        def cold(ids):
            bot.storage.close()
            new=ChatBot("cold",**opts)
            actual={s.text for s in new.storage.filter(conversation="sweep")}
            assert actual=={f"record-{i}" for i in ids}
            assert str(new.get_response("Where is our meeting?"))=="In the library."
            new.storage.close()
        return threaded(op),threaded(cold)
    from sqlalchemy.ext.asyncio import create_async_engine
    engine=create_async_engine(async_uri,pool_pre_ping=True)
    if project=="openai":
        from agents.extensions.memory.sqlalchemy_session import SQLAlchemySession
        seed=SQLAlchemySession("seed",engine=engine,create_tables=True)
        message=[{"role":"user","content":"existing seed 你好🪶"}]
        await seed.add_items(message)
        def items(i):return [{"role":"user","content":f"request {i}"},{"role":"assistant","content":f"answer {i} 你好🪶"}]
        async def op(kind,i):
            if kind=="write":
                fresh=SQLAlchemySession(f"s{i}",engine=engine)
                await fresh.add_items(items(i))
                assert await fresh.get_items()==items(i)
            else:assert await seed.get_items()==message
        async def cold(ids):
            await engine.dispose()
            for i in ids:
                assert await SQLAlchemySession(f"s{i}",engine=engine).get_items()==items(i)
            await engine.dispose()
        return op,cold
    if project!="adk":raise ValueError(project)
    from google.adk.sessions import DatabaseSessionService
    from google.adk.events import Event,EventActions
    from google.genai import types
    service=DatabaseSessionService(db_engine=engine)
    def args(key):return dict(app_name="bench",user_id="demo",session_id=key)
    await service.create_session(**args("seed"),state={"exists":True})
    async def op(kind,i):
        if kind=="write":
            ses=await service.create_session(**args(f"s{i}"),state={"value":i})
            evt=Event(id=f"e{i}",invocation_id=f"i{i}",author="agent",content=types.Content(role="model",parts=[types.Part(text=f"antwort {i} 🪶")]),actions=EventActions(state_delta={"done":True}))
            await service.append_event(ses,evt)
        else:assert (await service.get_session(**args("seed"))).state=={"exists":True}
    async def cold(ids):
        await service.close();await engine.dispose()
        new=DatabaseSessionService(db_engine=engine)
        for i in ids:
            ses=await new.get_session(**args(f"s{i}"))
            assert ses.state=={"value":i,"done":True} and len(ses.events)==1 and ses.events[0].content.parts[0].text==f"antwort {i} 🪶"
        await new.close();await engine.dispose()
    return op,cold

async def run(project,name):
    out=ROOT/"results"/name;out.mkdir();create(name)
    loop=asyncio.get_running_loop()
    loop.set_default_executor(concurrent.futures.ThreadPoolExecutor(128))
    op,cold=await build_adapter(project,name,out)
    seq=0; successful=[]; phases=[]
    with (out/"events.jsonl").open("x",buffering=1) as journal:
        for profile in ("read","write","mixed"):
            best=0;stalled=0
            for width in (1,2,4,8,16,32,64,128):
                environment=sample(out)
                latency=[]; errors=[]
                start=loop.time()
                async def actor():
                    nonlocal seq
                    while loop.time()-start<4:
                        i=seq;seq+=1
                        method=("write" if i%3==0 else "read") if profile=="mixed" else profile
                        journal.write(json.dumps(["intent",i,method])+"\n")
                        begin=loop.time()
                        try:
                            await asyncio.wait_for(op(method,i),timeout=55)
                        except Exception as exc:
                            errors.append(repr(exc));journal.write(json.dumps(["error",i,repr(exc)])+"\n")
                            return
                        latency.append(loop.time()-begin)
                        if method=="write":successful.append(i)
                        journal.write(json.dumps(["ack",i])+"\n")
                await asyncio.gather(*(actor() for _ in range(width)))
                elapsed=loop.time()-start
                rate=len(latency)/elapsed; latency.sort()
                stalled=stalled+1 if width>=16 and rate<=best*1.05 else 0;best=max(best,rate)
                row=dict(environment_before=environment,environment_after=sample(out),profile=profile,clients=width,seconds=elapsed,ack=len(latency),errors=len(errors),first_error=errors[:1],ops_s=rate,p95_ms=1000*latency[math.ceil(.95*len(latency))-1] if latency else None)
                row["boundary"] = "application or database error" if errors else ("two increases under 5% of peak throughput" if stalled>=2 else ("128 client harness ceiling" if width==128 else None))
                phases.append(row);(out/"phases.json").write_text(json.dumps(phases,indent=2))
                os.fsync(journal.fileno());print(json.dumps(row),flush=True)
                if errors or stalled>=2:break
    await cold(successful)
    att=json.loads((ROOT/"results/main-live-verified.json").read_text())
    (out/"readback.json").write_text(json.dumps(dict(project=project,build=att["sha"],binary_sha256=att["binary_sha256"],verified_write_acks=len(successful),total_acks=sum(r['ack'] for r in phases),errors=sum(r['errors'] for r in phases))))
if __name__=="__main__":asyncio.run(run(*sys.argv[1:]))
