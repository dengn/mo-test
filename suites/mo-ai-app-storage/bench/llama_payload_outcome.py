"""Read the exact failed and successful LlamaIndex threads and replay the rejected size on SQLite."""
import asyncio
import fcntl
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from component_trial import dump
from payload_fixture import material
from workload_metadata import snapshot
from llama_index.core.base.llms.types import ChatMessage
from llama_index.core.storage.chat_store.sql import SQLAlchemyChatStore

ROOT=Path(__file__).resolve().parents[1]


async def child(mode,url,size):
    if url.startswith("mysql+asyncmy:"):
        url=url.replace("mysql+asyncmy:","matrixone+asyncmy:",1)
    store=SQLAlchemyChatStore(table_name="message_store",async_database_uri=url)
    try:
        def messages(i,body):
            return [ChatMessage(role="user",content=f"问题 {i}"),ChatMessage(role="assistant",content=body)]
        if mode=="write":
            await store.add_messages("thread--1",messages(-1,"答复 -1 🪶"))
            await store.add_messages("thread-0",messages(0,material(size)))
            return
        seed=await store.get_messages("thread--1")
        assert [(r.role.value,r.content) for r in seed]==[("user","问题 -1"),("assistant","答复 -1 🪶")]
        rows=await store.get_messages("thread-0")
        if not rows:
            return dict(seed_messages=len(seed),thread_messages=0)
        assert len(rows)==2 and rows[0].role.value=="user" and rows[0].content=="问题 0" and rows[1].role.value=="assistant"
        data=rows[1].content.encode()
        return dict(seed_messages=len(seed),thread_messages=len(rows),bytes=len(data),sha256=hashlib.sha256(data).hexdigest())
    finally:
        await store._async_engine.dispose()


def main(stage):
    out=ROOT/"results"
    att=json.loads((out/"main-live-verified.json").read_text())
    tag=att["sha"][:8]
    assert stage.startswith("sweep_llama_payload_outcome_"+tag+"_")
    folder=out/stage;folder.mkdir()
    snapshot("llama",folder,"cold access through the application on both original size-probe databases and a reopened SQLite reference")
    def run(mode,url,size,name):
        log=folder/(name+".log")
        result=folder/(name+".json")
        with log.open("wb") as f:
            subprocess.run([sys.executable,__file__,mode,url,str(size),str(result)],cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=160)
        if result.is_file():
            return json.loads(result.read_text())
    results={}
    with (out/".measurement-window.lock").open("a") as gate,tempfile.TemporaryDirectory(prefix="llama-oracle-") as directory:
        fcntl.flock(gate,fcntl.LOCK_EX)
        for size in (32<<20,64<<20):
            db=f"sweep_size_llama_{tag}_{size}"
            payload=json.loads((out/db/"payload.json").read_text())
            good=size==32<<20
            assert payload["write_ack"]==good and payload["cold_verified"]==good
            uri="matrixone+asyncmy://root:111@127.0.0.1:16001/"+db
            observed=run("read",uri,size,"native-"+str(size))
            if good:
                assert observed["sha256"]==payload["sha256"] and observed["bytes"]==size
            else:
                assert observed["thread_messages"]==0
                uri="sqlite+aiosqlite:///"+str(Path(directory)/"reference.sqlite")
                run("write",uri,size,"sqlite-write")
                reference=run("read",uri,size,"sqlite-read")
                assert reference["sha256"]==payload["sha256"] and reference["bytes"]==size
                results["sqlite_64_mib"]=reference
            results["native_"+str(size)]=observed
    dump(folder/"verified.json",dict(build=att["sha"],binary_sha256=att["binary_sha256"],project="llama",results=results,
         packet_evidence=f"sweep_size_llama_{tag}_{64<<20}/server-packet-error.json",fresh_process_per_read=True))


if __name__=="__main__":
    if len(sys.argv)==2:
        main(sys.argv[1])
    else:
        mode,url,size,receipt=sys.argv[1:]
        result=asyncio.run(child(mode,url,int(size)))
        if result is not None:dump(Path(receipt),result)
