"""Business-level shared and growing workloads for the original service integrations."""
import asyncio
import hashlib
import json
import os
import secrets
import socket
import subprocess
import time
from pathlib import Path
PROJECTS={"memos","optuna","oneapi","lightrag"}

async def build(project,name,out):
    root=Path(__file__).resolve().parents[1]
    read_after_restart=None
    def key(i):return f"local{i+2:012}x"
    if project=="memos":
        from memos_app import manager
        from memos.mem_user.user_manager import UserRole
        app=manager(name)
        def put(i):
            uid=key(i)
            assert app.create_user("用户 "+uid,UserRole.USER,uid)==uid
            assert app.create_cube("资料 "+uid,uid,"本地/"+uid,uid)==uid
        def get(i):
            uid=key(i);user=app.get_user(uid);cubes=app.get_user_cubes(uid)
            assert user.user_name=="用户 "+uid and user.role==UserRole.USER and len(cubes)==1 and cubes[0].owner_id==uid and cubes[0].cube_path=="本地/"+uid
        def reopen():
            nonlocal app
            app.close();app=manager(name)
        def finish():app.close()
    elif project=="optuna":
        import optuna
        from optuna_trial import storage
        optuna.logging.set_verbosity(optuna.logging.WARNING)
        native=storage(name);study=optuna.create_study(storage=native,study_name="training",direction="maximize")
        receipts={}
        def put(i):
            trial=study.ask();val=trial.suggest_float("rate",0.001,1.0)
            trial.set_user_attr("sample",key(i));trial.report(val,1);study.tell(trial,val)
            receipts[i]=(trial._trial_id,val)
        def get(i):
            tid,val=receipts[i];trial=native.get_trial(tid)
            assert trial.value==val and trial.params["rate"]==val and trial.intermediate_values=={1:val} and trial.user_attrs["sample"]==key(i)
        def reopen():
            nonlocal native,study
            native.remove_session();native.engine.dispose();native=storage(name);study=optuna.load_study(storage=native,study_name="training")
        def finish():native.remove_session();native.engine.dispose()
    elif project=="oneapi":
        from oneapi_trial import rpc
        with socket.socket() as sock:sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
        admin=secrets.token_hex(16)
        env=dict(os.environ,PORT=str(port),LISTEN_HOST="127.0.0.1",INITIAL_ROOT_ACCESS_TOKEN=admin,INITIAL_ROOT_TOKEN=secrets.token_hex(16),SESSION_SECRET=secrets.token_hex(32),TIKTOKEN_CACHE_DIR=str(root/"cache/one-api-tokenizers"),TZ="UTC",SQL_DSN=f"root:111@tcp(127.0.0.1:16001)/{name}?charset=utf8mb4&parseTime=True&loc=UTC")
        env["GLOBAL_API_RATE_LIMIT"]="1000000"
        (out/"gateway-limits.json").write_text(json.dumps(dict(
            configured_requests_per_ip=1000000,window_seconds=180,upstream_source_default=240,
            default_shared="batch-ec945a63/results/sweep_oneapi_ec945a63/phases.json",
            default_capacity="batch-ec945a63/results/sweep_capacity_oneapi_ec945a63/readback.json",
            local_scope="one dedicated loopback gateway and its isolated test database"),indent=2))
        logfile=(out/"gateway.log").open("ab")
        def launch():
            proc=subprocess.Popen([root/"bins/one-api-loopback"],env=env,cwd=out,stdout=logfile,stderr=logfile)
            for _ in range(180):
                if proc.poll() is not None:raise RuntimeError("One API gateway exited")
                try:
                    if rpc(port,"/api/status")["success"]:return proc
                except OSError:pass
                time.sleep(.25)
            proc.terminate();proc.wait(timeout=15);raise TimeoutError("gateway readiness")
        gateway=await asyncio.to_thread(launch)
        issued={}
        def credential_digest(token):
            return hashlib.sha256(token["key"].encode()).hexdigest()
        def put(i):
            response=rpc(port,"/api/token/",admin,dict(name=key(i),expired_time=-1,remain_quota=5000));assert response["success"],response.get("message")
            token=response["data"]
            assert token["name"]==key(i) and token["remain_quota"]==5000 and token["expired_time"]==-1 and token["key"]
            issued[i]=(token["id"],credential_digest(token))
        def get(i):
            response=rpc(port,"/api/token/search?keyword="+key(i),admin)
            assert response["success"] and [(r["name"],r["remain_quota"]) for r in response["data"]]==[(key(i),5000)]
        def read_after_restart(i):
            identity,digest=issued[i]
            response=rpc(port,"/api/token/"+str(identity),admin)
            assert response["success"],response.get("message")
            token=response["data"]
            assert (token["id"],token["name"],token["remain_quota"],token["expired_time"],credential_digest(token))==(identity,key(i),5000,-1,digest)
        def reopen():
            nonlocal gateway
            gateway.terminate();gateway.wait(timeout=15)
            with (out/"issued-token-receipts.jsonl").open("x") as log:
                for index,(identity,digest) in sorted(issued.items()):
                    log.write(json.dumps(dict(sequence=index,id=identity,name=key(index),credential_sha256=digest))+"\n")
            gateway=launch()
        def finish():gateway.terminate();gateway.wait(timeout=15);logfile.close()
    elif project=="lightrag":
        from lightrag_vectors import make,records,vector
        from lightrag.kg.shared_storage import initialize_share_data
        os.environ["MATRIXONE_VECTOR_URL"]="mysql+pymysql://root:111@127.0.0.1:16001/"+name
        initialize_share_data()
        def opened():return make("MatrixOneVectorStorage",out)
        app=opened();await app.initialize()
        async def put(i):await app.upsert(records(i+1,i+2))
        async def get(i):
            n=i+1;tag=f"d{n:08}";s=f"测试 sentence {n}"
            row=await app.get_by_id(tag)
            assert row and row["content"]==s and row["meta"]["rank"]==n
            if i<0:
                hits=await app.query("",1,query_embedding=vector(s).tolist());assert hits and hits[0]["id"]==tag
        async def reopen():
            nonlocal app
            await app.index_done_callback();await app.finalize();app=opened();await app.initialize()
        async def finish():await app.finalize()
    else:raise ValueError(project)
    if project!="lightrag":
        def thread(fn):
            async def call(*args):return await asyncio.to_thread(fn,*args)
            return call
        put,get,reopen,finish=map(thread,(put,get,reopen,finish))
        if read_after_restart is not None:read_after_restart=thread(read_after_restart)
    await put(-1)
    async def op(kind,i):await (put(i) if kind=="write" else get(-1))
    async def cold(ids):
        await reopen()
        try:
            await get(-1)
            for j in range(0,len(ids),8):
                group=ids[j:j+8]
                cold_lookup=read_after_restart or get
                await asyncio.gather(*(cold_lookup(i) for i in group))
                if (j+len(group))%256==0 or j+len(group)==len(ids):
                    temp=out/"cold-progress.part"
                    temp.write_text(json.dumps(dict(checked=j+len(group),expected=len(ids))))
                    temp.replace(out/"cold-progress.json")
        finally:await finish()
    op.read_record=get
    return op,cold
