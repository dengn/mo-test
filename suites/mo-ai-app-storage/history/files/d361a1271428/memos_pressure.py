"""Drive real MemOS operations with closed-loop clients and retain per-operation receipts."""
import concurrent.futures
import datetime
import hashlib
import itertools
import json
import math
import os
import shutil
import sys
import threading
import time
from pathlib import Path

import pymysql
from memos import MOSConfig
from memos.mem_user.user_manager import UserRole
from memos_app import ROOT, config, forbid_sqlite, manager
from testdb import create

class ResourceLimit(Exception):
    pass

def resources():
    cg = Path("/sys/fs/cgroup")
    stats = dict(line.split() for line in (cg / "memory.stat").read_text().splitlines())
    working = int((cg / "memory.current").read_text()) - int(stats["inactive_file"])
    free = shutil.disk_usage(ROOT).free
    if working > 12 * 2**30 or free < 2 * 2**30:
        raise ResourceLimit(f"working_bytes={working} disk_free={free}")
    return {"working_bytes":working,"disk_free":free}

def store(path, value):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)

def check(test, reason):
    if not test:
        raise AssertionError(reason)

def operation(m, cfg, name, number):
    user = f"u{number % 128:04}"
    cube = "c" + user[1:]
    key = f"{name}{number:09}"
    if name == "mixed":
        method = ("read","write","acl","config","scan")[number % 5]
    else:
        method = name
    if method == "read":
        row=m.get_user(user)
        check(row.user_id==user and row.user_name=="用户"+user and row.role is UserRole.USER and row.is_active and row.created_at is not None, "wrong user")
    elif method == "write":
        check(m.create_user("写入"+key,UserRole.GUEST,key)==key,"user create")
        check(m.get_user(key).user_name=="写入"+key,"user readback")
    elif method == "acl":
        check(m.create_cube("语料"+key,user,None,key)==key,"cube create")
        check(m.add_user_to_cube("root",key),"add access")
        check(m.validate_user_cube_access("root",key),"missing grant")
        check(m.remove_user_from_cube("root",key),"remove access")
        check(not m.validate_user_cube_access("root",key),"retained grant")
    elif method == "config":
        data=cfg.model_copy(update={"session_id":key})
        check(m.save_user_config(key,data),"config save")
        check(m.get_user_config(key)==data,"config roundtrip")
    elif method == "scan":
        rows=m.get_user_cubes(user)
        check(any(x.cube_id==cube and x.cube_name=="资料"+cube for x in rows),"scan missing seed")
        check(all(x.owner_id==user and x.is_active for x in rows),"foreign access")
    return {"method":method,"user":user,"key":key}

def stage(m,cfg,profile,width,serial,journal,lock):
    times=[]; errors=[]; started=threading.Barrier(width+1)
    def emit(obj):
        with lock:
            journal.write(json.dumps(obj,ensure_ascii=False)+"\n")
    def work():
        started.wait()
        while time.monotonic() < until[0]:
            i=next(serial)
            emit(dict(event="intent",i=i,profile=profile,width=width))
            t=time.perf_counter()
            try:
                ret=operation(m,cfg,profile,i)
            except Exception as exc:
                errors.append(repr(exc))
                emit(dict(event="error",i=i,reason=repr(exc)))
                return
            elapsed=time.perf_counter()-t
            times.append(elapsed)
            emit(dict(event="ack",i=i,ms=elapsed*1000,**ret))
    with concurrent.futures.ThreadPoolExecutor(width) as pool:
        until=[0.]
        futures=[pool.submit(work) for _ in range(width)]
        t0=time.monotonic()
        until[0]=t0+5
        started.wait()
        for f in futures: f.result()
        elapsed=time.monotonic()-t0
    journal.flush()
    os.fsync(journal.fileno())
    times.sort()
    def quant(q):
        return round(1000*times[math.ceil(q*len(times))-1],3) if times else None
    return dict(profile=profile,clients=width,seconds=elapsed,ack=len(times),errors=len(errors),first_error=errors[:1],ops_s=len(times)/elapsed,p50_ms=quant(.5),p95_ms=quant(.95),p99_ms=quant(.99),**resources())

def pressure(db):
    out=ROOT/"results"/db
    out.mkdir()
    create(db)
    sys.addaudithook(forbid_sqlite)
    m=manager(db)
    cfg=config()
    (out/"config-template.json").write_text(cfg.model_dump_json(warnings=False))
    for i in range(128):
        user=f"u{i:04}"; cube=f"c{i:04}"
        check(m.create_user("用户"+user,UserRole.USER,user)==user,"seed user")
        check(m.create_cube("资料"+cube,user,"知识/🪶",cube)==cube,"seed cube")
    serial=itertools.count()
    results=[]
    with (out/"operations.jsonl").open("x",buffering=1) as journal:
        for profile in ("read","write","acl","config","scan","mixed"):
            best=0
            stalled=0
            for width in (1,4,8,16,32,64,128,256,512):
                resources()
                row=stage(m,cfg,profile,width,serial,journal,threading.Lock())
                if width>=16 and row["ops_s"]<=best*1.05:
                    stalled+=1
                else:
                    stalled=0
                best=max(best,row["ops_s"])
                row["boundary"]=("application error" if row["errors"] else
                    "two successive increases below 5% over previous peak" if stalled>=2 else
                    "client sweep ceiling" if width==512 else None)
                results.append(row)
                store(out/"pressure.json",results)
                print(json.dumps(row),flush=True)
                if row["boundary"]: break
    m.close()

TABLES={"users":"user_id","cubes":"cube_id","user_cube_association":"user_id,cube_id","user_configs":"user_id"}

def snapshot(db):
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=db) as conn:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            report={}
            for table,key in TABLES.items():
                cur.execute(f"SELECT * FROM {table} ORDER BY {key}")
                rows=cur.fetchall()
                report[table]=rows
            return report

def encode(row):
    return json.dumps(row,default=str,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()

def audit(db):
    sys.addaudithook(forbid_sqlite)
    out=ROOT/"results"/db
    raw=snapshot(db)
    hashes={k:hashlib.sha256(encode(v)).hexdigest() for k,v in raw.items()}
    counts={k:len(v) for k,v in raw.items()}
    users={r["user_id"]:r for r in raw["users"]}
    cubes={r["cube_id"]:r for r in raw["cubes"]}
    acl={(r["user_id"],r["cube_id"]) for r in raw["user_cube_association"]}
    configs={r["user_id"]:r for r in raw["user_configs"]}
    for rows in raw.values():
        for r in rows:
            check(r["created_at"] is not None,"missing timestamp")
    intents={}; acks={}; errors={}
    for line in (out/"operations.jsonl").open():
        row=json.loads(line)
        {"ack":acks,"intent":intents,"error":errors}[row["event"]][row["i"]]=row
    check(set(intents)==set(acks)|set(errors) and set(acks).isdisjoint(errors),"unfinished receipts")
    cfg=MOSConfig.model_validate_json((out/"config-template.json").read_text())
    for r in acks.values():
        method,key,user=r["method"],r["key"],r["user"]
        if method=="write":
            u=users[key]
            check(u["user_name"]=="写入"+key and u["role"]=="GUEST" and u["is_active"]==1,"bad persisted user")
        elif method=="acl":
            c=cubes[key]
            check(c["cube_name"]=="语料"+key and c["cube_path"] is None and c["owner_id"]==user and (user,key) in acl and ("root",key) not in acl,"bad persisted ACL")
        elif method=="config":
            check(json.loads(configs[key]["config_data"])==cfg.model_copy(update={"session_id":key}).model_dump(mode="json",warnings=False),"bad persisted config")
    # Verify nonempty records after a real pool reopen, then check all raw fields again.
    m=manager(db)
    for i in range(128):
        user=f"u{i:04}"; cube=f"c{i:04}"
        check(m.validate_user_cube_access(user,cube) and m.get_cube(cube).cube_path=="知识/🪶","cold seed mismatch")
    m.close()
    after=snapshot(db)
    check(all(hashlib.sha256(encode(after[k])).hexdigest()==v for k,v in hashes.items()),"cold state changed")
    (out/"raw.json").write_bytes(encode(after))
    store(out/"recovery.json",dict(counts=counts,sha256=hashes,intents=len(intents),acks=len(acks),error_receipts=errors,cold_seed_checks=128))
if __name__=="__main__":
    {"pressure":pressure,"audit":audit}[sys.argv[1]](sys.argv[2])
