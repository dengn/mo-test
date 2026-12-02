"""Test progressively larger path and serialized MOS configuration values."""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from memos_app import ROOT, config, forbid_sqlite, manager
from memos_pressure import resources, store
from testdb import create

def trial(db, kind, size, read_only=False):
    sys.addaudithook(forbid_sqlite)
    m=manager(db)
    key=f"{kind}{size}"
    value="🪶汉字\x00ab"*(size//13)  # UTF-8 bytes = 13 per full unit
    value += "a"*(size-len(value.encode()))
    assert len(value.encode())==size
    if kind=="path":
        if not read_only:
            assert m.create_cube(key,"root",value,key)==key
        assert m.get_cube(key).cube_path==value
    else:
        model=config().model_copy(update={"session_id":value})
        if not read_only:
            assert m.save_user_config(key,model)
        stored=m.get_user_config(key)
        assert stored is not None and stored.session_id==value
    m.close()

def supervise(db):
    out=ROOT/"results"/db
    out.mkdir()
    create(db)
    completed=[]
    closed=set()
    for size in (1024,16384,262144,1048576,4194304,8388608,16777216,33554432,67108864,134217728,268435456,536870912):
        for kind in ("path","config"):
            if kind in closed: continue
            record={"kind":kind,"utf8_bytes":size}
            with (out/f"{kind}-{size}.log").open("wb") as f:
                for action in ("write_read","cold_read"):
                    resources()
                    start=time.monotonic()
                    child=subprocess.Popen([sys.executable,__file__,action,db,kind,str(size)],stdout=f,stderr=f,start_new_session=True)
                    limit=None
                    while child.poll() is None:
                        try:
                            resources()
                            if time.monotonic()-start>300: limit="300 second client budget"
                        except Exception as exc:
                            limit=str(exc)
                        if limit:
                            os.killpg(child.pid,signal.SIGTERM)
                            try:child.wait(timeout=5)
                            except subprocess.TimeoutExpired:
                                os.killpg(child.pid,signal.SIGKILL)
                            break
                        time.sleep(.2)
                    code=child.wait()
                    record[action]={"seconds":time.monotonic()-start,"exit":code,"guard":limit}
                    if code or limit:
                        closed.add(kind)
                        break
            completed.append(record); store(out/"payload.json",completed)
            print(json.dumps(record),flush=True)
        if len(closed)==2: break

if __name__=="__main__":
    if sys.argv[1]=="run":supervise(sys.argv[2])
    else:trial(sys.argv[2],sys.argv[3],int(sys.argv[4]),sys.argv[1]=="cold_read")
