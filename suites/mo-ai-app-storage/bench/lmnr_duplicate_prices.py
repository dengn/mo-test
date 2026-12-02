"""Create the same normalized price key from independent application processes and reconcile the winner."""
import asyncio
from collections import Counter
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time

import psycopg
import pymysql
from component_trial import dump
from load_environment import sample
from measurement_window import MeasurementWindow
from workload_metadata import snapshot

async def series(root,folder,backend,env,program):
    phases=[]
    async def receive(proc):
        while True:
            line=await asyncio.wait_for(proc.stdout.readline(),90)
            if not line:raise RuntimeError(f"{backend} application exited before returning a result")
            if line.startswith(b"MO_PRICES "):return json.loads(line[10:])
    async def start(log):
        proc=await asyncio.create_subprocess_exec(*program,cwd=root/"npm-lmnr",env=env,stdin=asyncio.subprocess.PIPE,
                                                  stdout=asyncio.subprocess.PIPE,stderr=log)
        try:assert (await receive(proc))["ready"]
        except BaseException:
            if proc.returncode is None:proc.kill()
            await proc.wait()
            raise
        return proc
    async def request(proc,data):
        proc.stdin.write(json.dumps(data).encode()+b"\n")
        await proc.stdin.drain()
        return await receive(proc)
    async def close(proc):
        proc.stdin.close()
        try:await asyncio.wait_for(proc.wait(),15)
        except asyncio.TimeoutError:
            proc.kill();await proc.wait()
        if proc.returncode:raise RuntimeError(f"{backend} worker exited with {proc.returncode}")
    with (folder/(backend+"-workers.log")).open("ab") as log:
        workers=[]
        try:
            for _ in range(4):workers.append(await start(log))
            for width in (1,2,4,8,16,32,64,128):
                active=workers[:min(width,len(workers))]
                before=sample(folder)
                started=time.monotonic()
                grouped=await asyncio.gather(*(request(p,dict(width=width,writers=list(range(i,width,len(active)))))
                                               for i,p in enumerate(active)))
                seconds=time.monotonic()-started
                replies=[v for group in grouped for v in group]
                timings=sorted(v["ms"] for v in replies)
                counts=Counter(v["status"] for v in replies)
                assert len(replies)==width
                phases.append(dict(width=width,application_processes=len(active),seconds=seconds,
                     requests_per_second=width/seconds,p95_ms=timings[math.ceil(.95*width)-1],counts=dict(counts),
                     environment_before=before,environment_after=sample(folder),outcomes=replies))
                dump(folder/(backend+"-levels.json"),phases)
        finally:await asyncio.gather(*(close(p) for p in workers))
        reader=await start(log)
        try:rows=await request(reader,{"read":True})
        finally:await close(reader)
    dump(folder/(backend+"-cold.json"),rows)
    assert len(rows)==len(phases)
    winners={}
    for phase in phases:
        width=phase["width"]
        accepted=[e["writer"] for e in phase["outcomes"] if e["status"]=="created"]
        matches=[r for r in rows if r["provider"]=="local" and r["model"]=="shared-"+str(width)]
        assert len(accepted)==len(matches)==1 and matches[0]["costs"]=={"writer":accepted[0]}, (width,accepted,matches)
        winners[width]=accepted[0]
    return dict(verified_winners=winners,attempts=sum(p["width"] for p in phases),
                outcomes=dict(sum((Counter(p["counts"]) for p in phases),Counter())))

async def run(database):
    assert re.fullmatch(r"sweep_lmnr_duplicate_prices_[a-f0-9]{8}_\d+",database)
    root=Path(__file__).resolve().parents[1]
    folder=root/"results"/database;folder.mkdir()
    snapshot("lmnr",folder,"concurrent duplicate creation")
    gate=MeasurementWindow(folder)
    source=root/"sources/lmnr/frontend/lib"
    kit=root/"npm-lmnr"
    script=kit/(root.name+"-duplicate-prices.ts")
    shutil.copyfile(root/"bench/lmnr-duplicate-prices.ts",script)
    program=[root/"npm-vane/node_modules/.bin/tsx","--tsconfig",kit/"tsconfig.json",script]
    env=dict(os.environ,REDIS_URL="")
    env.pop("DATABASE_URL",None);env.pop("LMNR_COST_MATRIXONE_URL",None)
    parent="INSERT INTO projects(id) VALUES ('00000000-0000-4000-8000-000000000001')"
    with tempfile.TemporaryDirectory(prefix="lp-",dir=root.parent/"home") as runtime:
        os.environ["XDG_RUNTIME_DIR"]=runtime
        from pgserver import get_server
        pg=get_server(folder/"pg-ref",cleanup_mode="stop")
        try:
            info=pg.get_postmaster_info()
            with psycopg.connect(host=str(info.socket_dir),port=info.port,user="postgres",dbname="postgres",autocommit=True) as db:
                db.execute("CREATE TABLE projects (id uuid PRIMARY KEY)");db.execute(parent)
                db.execute((source/"db/migrations/0072_redundant_star_brand.sql").read_text().replace("--> statement-breakpoint",""))
            pg_env=dict(env,DATABASE_HOST=str(info.socket_dir),DATABASE_PORT=str(info.port),DATABASE_USERNAME="postgres",DATABASE_DATABASE="postgres")
            reference=await series(root,folder,"postgres",pg_env,program)
        finally:pg.cleanup()
    from app_sweep import create
    create(database)
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=database,autocommit=True) as db,db.cursor() as cur:
        cur.execute("CREATE TABLE projects (id CHAR(36) PRIMARY KEY)");cur.execute(parent)
        cur.execute((source/"actions/custom-model-costs/matrixone.sql").read_text())
    native_env=dict(env,LMNR_COST_MATRIXONE_URL="mysql://root:111@127.0.0.1:16001/"+database)
    native=await series(root,folder,"matrixone",native_env,program)
    gate.recovery()
    att=json.loads((root/"results/main-live-verified.json").read_text())
    dump(folder/"verified.json",dict(build=att["sha"],binary_sha256=att["binary_sha256"],postgres=reference,matrixone=native,
         contract="one persisted price per normalized project, provider and model; independent process reads each winning writer"))
    gate.done()
if __name__=="__main__":asyncio.run(run(sys.argv[1]))
