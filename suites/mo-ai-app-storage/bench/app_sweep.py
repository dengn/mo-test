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
        att=json.loads((ROOT/"results/main-live-verified.json").read_text())
        cur.execute("SELECT git_version(), UNIX_TIMESTAMP(build_version()), VERSION()")
        short,epoch,version=cur.fetchone()
        expected_epoch=att.get("server_build_epoch")
        if expected_epoch is None:
            built=json.loads((ROOT/"results/main-version.json").read_text())["build_info"]
            expected_epoch=int(next(line.partition(":")[2] for line in built.splitlines() if line.strip().lower().startswith("buildtime:")))
        if len(short)<7 or not att["sha"].startswith(short) or int(epoch)!=expected_epoch or version!=att["version"]:
            raise RuntimeError("Workload connection belongs to an unexpected MatrixOne build")
        cur.execute(f"CREATE DATABASE `{name}`")
        folder=ROOT/"results"/name
        if folder.is_dir():
            from component_trial import dump
            dump(folder/"service-identity.json",dict(main=att["sha"],binary_sha256=att["binary_sha256"],
                 sql_git_commit=short,sql_build_epoch=int(epoch),sql_version=version,sql_connection_id=db.thread_id(),database=name))

async def build_adapter(project,name,out):
    from cold_connections import RecoveryConnections
    from measurement_window import MeasurementWindow
    window=MeasurementWindow(out)
    observer=RecoveryConnections(name,out)
    op,recover=await application_operations(project,name,out)
    async def cold(ids):
        window.recovery()
        await observer.renew()
        await recover(ids)
        observer.finish(has_records=bool(ids))
        window.done()
    return op,cold

async def application_operations(project,name,out):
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

async def run(project, name):
    from component_trial import dump
    from workload_metadata import snapshot

    out = ROOT / "results" / name
    out.mkdir()
    snapshot(project, out, "shared")
    create(name)
    loop = asyncio.get_running_loop()
    loop.set_default_executor(concurrent.futures.ThreadPoolExecutor(512))
    op, cold = await build_adapter(project, name, out)
    sequence = 0
    successful = []
    phases = []
    sustained = []
    random_reads = []
    with (out / "events.jsonl").open("x", buffering=1) as journal:
        async def measure(profile, width, duration, keys=None):
            if hasattr(op,"prepare_width"):await op.prepare_width(width)
            pool_config=out/"client-config.json"
            pool=json.loads(pool_config.read_text()) if pool_config.is_file() else {}
            lookup_counter=0
            lookup_keys=set()
            environment = sample(out)
            latency = []
            errors = []
            started = loop.time()

            async def actor():
                nonlocal sequence,lookup_counter
                while loop.time() - started < duration:
                    record = sequence
                    sequence += 1
                    method = ("write" if record % 3 == 0 else "read") if profile == "mixed" else profile
                    if keys is None:
                        entry=["intent",record,method]
                        request=op(method,record)
                    else:
                        target=keys[lookup_counter%len(keys)]
                        lookup_counter+=1
                        lookup_keys.add(target)
                        entry=["intent",record,method,target]
                        request=op.read_record(target)
                    journal.write(json.dumps(entry) + "\n")
                    begin = loop.time()
                    try:
                        await asyncio.wait_for(request, timeout=55)
                    except Exception as exc:
                        error = repr(exc)
                        errors.append(error)
                        journal.write(json.dumps(["error", record, error]) + "\n")
                        return
                    latency.append(loop.time() - begin)
                    if method == "write":
                        successful.append(record)
                    journal.write(json.dumps(["ack", record]) + "\n")

            await asyncio.gather(*(actor() for _ in range(width)))
            elapsed = loop.time() - started
            latency.sort()
            def percentile(fraction):
                return round(1000 * latency[math.ceil(fraction * len(latency)) - 1], 3) if latency else None
            os.fsync(journal.fileno())
            return dict(environment_before=environment, environment_after=sample(out), profile=profile,
                        clients=width, application_processes=pool.get("warm_processes"),application_client_model=pool.get("model"),
                        seconds=elapsed, planned_seconds=duration, ack=len(latency),
                        distinct_lookup_keys=len(lookup_keys) if keys is not None else None,
                        errors=len(errors), first_error=errors[:1], ops_s=len(latency)/elapsed,
                        p50_ms=percentile(.50), p95_ms=percentile(.95), p99_ms=percentile(.99))

        for profile in ("read", "write", "mixed"):
            best = 0
            stalled = 0
            for width in (1, 2, 4, 8, 16, 32, 64, 128, 256, 512):
                row = await measure(profile, width, 4)
                rate = row["ops_s"]
                stalled = stalled+1 if width>=16 and rate<=best*1.05 else 0
                prior_peak=best
                best = max(best,rate)
                row["prior_peak_ops_s"]=prior_peak
                row["throughput_plateau"] = stalled>=2
                row["boundary"] = "application or database error" if row["errors"] else None
                if width>=128 and not row["errors"]:
                    ram=row["environment_after"]["memory"]
                    if width==512:
                        row["boundary"]="512 in-flight client harness ceiling"
                    elif rate<=prior_peak*1.05:
                        row["boundary"]="at least 128 clients and at most 5 percent gain over the previous peak"
                    elif ram["limit"]-ram["nonreclaimable_estimate"]<3*(1<<30):
                        row["boundary"]="less than 3 GiB working-set headroom before doubling concurrency"
                phases.append(row)
                dump(out/"phases.json", phases)
                print(json.dumps(row),flush=True)
                if row["boundary"]:
                    break
        mixed = [r for r in phases if r["profile"]=="mixed" and r["ack"]>0 and not r["errors"]]
        if mixed:
            peak = max(mixed,key=lambda r:r["ops_s"])
            observation = await measure("mixed",peak["clients"],30)
            observation["selected_from_peak_ops_s"] = peak["ops_s"]
            sustained.append(observation)
            dump(out/"sustained.json",sustained)
        reads=[r for r in phases if r["profile"]=="read" and r["ack"]>0 and not r["errors"]]
        if hasattr(op,"read_record") and successful and reads:
            import random
            keys=successful.copy()
            random.Random(417).shuffle(keys)
            peak=max(reads,key=lambda r:r["ops_s"])
            dispersed=await measure("random-read",peak["clients"],20,keys)
            dispersed.update(available_acknowledged_keys=len(keys),permutation_seed=417)
            random_reads.append(dispersed)
            dump(out/"random-reads.json",random_reads)
    await cold(successful)
    from counter_recovery import check
    check(project,out)
    att=json.loads((ROOT/"results/main-live-verified.json").read_text())
    dump(out/"readback.json", dict(project=project,build=att["sha"],binary_sha256=att["binary_sha256"],
         verified_write_acks=len(successful),total_acks=sum(r["ack"] for r in phases+sustained+random_reads),
         errors=sum(r["errors"] for r in phases+sustained+random_reads),sustained_seconds=sum(r["seconds"] for r in sustained)))

if __name__=="__main__":
    asyncio.run(run(*sys.argv[1:]))
