"""Extend Pezzo's prior 512-client read boundary using its real Prisma service and emitted SQL query counts."""
import asyncio
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from app_sweep import create
from node_steady import build as build_adapter
from component_trial import dump
from load_environment import sample
from resources import memory_snapshot
from workload_metadata import snapshot

ROOT=Path(__file__).resolve().parents[1]
KEYS=256


async def seed(folder):
    operation,cold=await build_adapter("pezzo",folder.name,folder)
    ids=list(range(KEYS))
    for start in range(0,KEYS,8):
        await asyncio.gather(*(operation("write",i) for i in ids[start:start+8]))
    await cold(ids)


def main(stage):
    out=ROOT/"results"
    att=json.loads((out/"main-live-verified.json").read_text())
    assert stage.startswith("sweep_pezzo_reads_"+att["sha"][:8]+"_")
    folder=out/stage;folder.mkdir()
    kit=ROOT/"npm-pezzo/matrixone"
    source=ROOT/"sources/pezzo/apps/server/src/app"
    files=("prisma.service.ts","prompt-environments/prompt-environments.service.ts")
    for name in files:assert (kit/name).read_bytes()==(source/name).read_bytes()
    node=ROOT/"bench/pezzo-read-batches.cjs"
    env=dict(os.environ,PEZZO_KIT=str(kit),NODE_PATH=str(kit/"node_modules"),
             PEZZO_MATRIXONE_URL="mysql://root:111@127.0.0.1:16001/"+stage,TS_NODE_SKIP_PROJECT="true",
             TS_NODE_COMPILER_OPTIONS=json.dumps(dict(module="commonjs",moduleResolution="node",target="ES2022",
                experimentalDecorators=True,emitDecoratorMetadata=True,esModuleInterop=True)))
    env.update(RAYON_NUM_THREADS="2",TOKIO_WORKER_THREADS="2")
    def run(mode,width,seconds,label):
        proc=subprocess.run(["node","-r",ROOT/"npm-enclave/node_modules/ts-node/register/transpile-only",node,mode,
            str(width),str(KEYS),str(seconds)],env=env,cwd=kit,capture_output=True,text=True,timeout=180)
        (folder/(label+".log")).write_text(proc.stdout+proc.stderr)
        proc.check_returncode()
        return json.loads(next(line[7:] for line in proc.stdout.splitlines() if line.startswith("RESULT ")))
    with (out/".measurement-window.lock").open("a") as gate:
        fcntl.flock(gate,fcntl.LOCK_EX)
        snapshot("pezzo",folder,"1024+ in-flight PromptEnvironmentsService lookups on hot and spread keys, compared with physical Prisma SELECTs")
        create(stage);asyncio.run(seed(folder))
        rows=[]
        for mode in ("hot","distributed"):
            best=0.0
            for width in (128,256,512,1024,2048,4096,8192,16384):
                before=sample(folder)
                row=run(mode,width,5,mode+"-"+str(width))
                after=sample(folder)
                row.update(environment_before=before,environment_after=after)
                assert row["calls"]==row["ack"]+row["errors"] and row["select_statements"]>0
                ram=memory_snapshot()
                if row["errors"]:row["boundary"]="application read error"
                elif width>=1024 and row["ops_s"]<=best*1.05:row["boundary"]="at most five percent gain over previous peak"
                elif ram["limit"]-ram["nonreclaimable_estimate"]<3*(1<<30)+row["peak_node_rss_bytes"]:row["boundary"]="insufficient working memory to double requests"
                elif width==16384:row["boundary"]="16384 in-flight harness limit"
                rows.append(row)
                dump(folder/"levels.json",rows)
                best=max(best,row["ops_s"])
                if "boundary" in row:break
        cold=run("verify",16,0,"cold")
        assert cold["checked"]==KEYS and cold["select_statements"]>0
    dump(folder/"verified.json",dict(project="pezzo",build=att["sha"],binary_sha256=att["binary_sha256"],
         source_sha256={name:hashlib.sha256((source/name).read_bytes()).hexdigest() for name in files},
         before_test_fresh_reads=KEYS,after_test_fresh_reads=cold["checked"],
         profiles={mode:next(r for r in rows if r["mode"]==mode and "boundary" in r)["boundary"] for mode in ("hot","distributed")}))
if __name__=="__main__":main(sys.argv[1])
