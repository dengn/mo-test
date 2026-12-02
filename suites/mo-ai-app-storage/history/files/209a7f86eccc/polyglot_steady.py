"""Keep native application processes alive across requests and replace them for cold recovery."""
import asyncio
import json
import os
from pathlib import Path
from node_steady import Client

PROJECTS={"geoflow","openagent","openfang","katib","ragflow","kfp"}

async def build(project,name,out):
    root=Path(__file__).resolve().parents[1]
    env=dict(os.environ)
    if project=="geoflow":
        runtime=root.parent/"cache/geoflow-php"
        env.update(DB_CONNECTION="mysql",DB_HOST="127.0.0.1",DB_PORT="16001",DB_USERNAME="root",DB_PASSWORD="111",DB_DATABASE=name,DB_COLLATION="utf8mb4_bin",LD_LIBRARY_PATH=str(runtime/"root/usr/lib/x86_64-linux-gnu")+":"+str(runtime/"root/lib/x86_64-linux-gnu"))
        cmd=[runtime/"root/usr/bin/php8.4","-c",runtime/"php.ini",root/"bench/geoflow-steady.php"]
        init=await asyncio.create_subprocess_exec(*cmd,"init",env=env,cwd=root)
        if await init.wait():raise RuntimeError("GEOFlow migration failed")
        workers=4
    elif project in {"katib","ragflow","kfp"}:
        cmd=[root/"bins"/(project+"-workload")]
        dsn=f"root:111@tcp(127.0.0.1:16001)/{name}?charset=utf8mb4&parseTime=true"
        env.update(DB_USER="root",DB_PASSWORD="111",KATIB_MYSQL_DB_HOST="127.0.0.1",KATIB_MYSQL_DB_PORT="16001",KATIB_MYSQL_DB_DATABASE=name,KFP_MATRIXONE_EXPERIMENT_TEST_DSN=dsn,RAGFLOW_WORKLOAD_DSN=dsn,GOMAXPROCS="4")
        if project=="ragflow":
            cmd+=["-test.v","-test.run=^TestMatrixOneApplicationWorker$","-test.timeout=60m"]
            env["LD_LIBRARY_PATH"]=os.pathsep.join([str(root.parent/"cache/ragflow-native/lib"),str(root.parent/"cache/debian-linker/unpack/usr/lib/x86_64-linux-gnu")])
        workers=1
    elif project=="openagent":
        cmd=[root/"go-openagent/openagent-steady"]
        env.update(OPENAGENT_CASE_DSN=f"root:111@tcp(127.0.0.1:16001)/{name}?charset=utf8mb4&parseTime=true",GOMAXPROCS="4")
        workers=1
    elif project=="openfang":
        cmd=[root/"rust-openfang/bin/openfang-steady",out/"ancillary.sqlite"]
        env["OPENFANG_MATRIXONE_KV_URL"]="mysql://root:111@127.0.0.1:16001/"+name
        workers=4
    else:raise ValueError(project)
    async def opened(label):
        f=(out/(label+".log")).open("ab",buffering=0)
        proc=await asyncio.create_subprocess_exec(*cmd,env=dict(env,BENCH_INIT="1" if label=="warm-0" else "0"),cwd=root,stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=f)
        return Client(proc,f)
    clients=[await opened("warm-0")]
    await clients[0].request("write",-1)
    for n in range(1,workers):
        client=await opened("warm-"+str(n));await client.request("read",-1);clients.append(client)
    counter=0
    (out/"client-config.json").write_text(json.dumps({"warm_processes":workers,"cold_processes":1,"project":project}))
    async def op(method,i):
        nonlocal counter
        client=clients[counter%workers];counter+=1
        await client.request(method,i if method=="write" else -1)
    async def cold(ids):
        await asyncio.gather(*(client.close() for client in clients))
        fresh=await opened("cold")
        try:
            await fresh.request("read",-1)
            for start in range(0,len(ids),8):
                group=ids[start:start+8]
                await asyncio.gather(*(fresh.request("read",i) for i in group))
                if start%256==0 or start+len(group)==len(ids):
                    progress=out/"cold-progress.json"
                    tmp=progress.with_suffix(".part")
                    tmp.write_text(json.dumps({"checked":start+len(group),"expected":len(ids)}))
                    tmp.replace(progress)
        finally:await fresh.close()
    async def lookup(i):
        nonlocal counter
        client=clients[counter%workers]
        counter+=1
        await client.request("read",i)
    op.read_record=lookup
    return op,cold
