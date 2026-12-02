"""Allocate output-file-style IDs in explicit transactions on dedicated local MatrixOne tables."""
from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
from pathlib import Path
from threading import Barrier
import time

import pymysql
from app_sweep import create
from measurement_window import active_case

root=Path(__file__).resolve().parents[1]
out=root/"results"
live=json.loads((out/"main-live-verified.json").read_text())
name="sweep_pyspur_native_sequence_"+live["sha"][:8]+"_1"
folder=out/name
folder.mkdir()
with (out/".measurement-window.lock").open("a") as gate:
    while True:
        fcntl.flock(gate,fcntl.LOCK_EX)
        assert (root.parent/"current-batch").resolve()==root
        if not active_case(out):break
        fcntl.flock(gate,fcntl.LOCK_UN)
        time.sleep(.3)
    create(name)
    options=dict(host="127.0.0.1",port=16001,user="root",password="111",database=name)
    with pymysql.connect(**options,autocommit=True) as connection,connection.cursor() as sql:
        sql.execute("CREATE SEQUENCE public_ids AS INT START WITH 1")
        sql.execute("CREATE TABLE allocated_ids (id INT PRIMARY KEY, request_no INT)")
    expected={}
    levels=[]
    start=0
    for clients,count in ((1,24),(8,192),(16,384),(32,384),(1,24)):
        barrier=Barrier(clients)
        def run(worker):
            accepted,failures={},[]
            with pymysql.connect(**options,autocommit=False) as db,db.cursor() as cursor:
                barrier.wait(timeout=30)
                for key in range(start+worker,start+count,clients):
                    try:
                        cursor.execute("SELECT nextval('public_ids')")
                        identity=int(cursor.fetchone()[0])
                        cursor.execute("INSERT INTO allocated_ids VALUES (%s,%s)",(identity,key))
                        db.commit()
                        accepted[key]=identity
                    except pymysql.MySQLError as exc:
                        failures.append(dict(key=key,code=exc.args[0],message=exc.args[1]))
                        db.rollback()
            return accepted,failures
        errors=[]
        with ThreadPoolExecutor(max_workers=clients) as pool:
            for accepted,failed in pool.map(run,range(clients)):
                expected.update(accepted)
                errors.extend(failed)
        levels.append(dict(clients=clients,calls=count,ack=count-len(errors),errors=errors))
        (folder/"levels.json").write_text(json.dumps(levels,indent=2))
        start+=count
    with pymysql.connect(**options,autocommit=True) as conn,conn.cursor() as sql:
        sql.execute("SELECT request_no,id FROM allocated_ids")
        assert dict(sql.fetchall())==expected
        assert len(set(expected.values()))==len(expected)
    count=sum(e["code"]==20101 and "sequence row" in e["message"] for l in levels for e in l["errors"])
    proof=dict(build=live["sha"],calls=start,ack=len(expected),sequence_errors=count,other_errors=start-len(expected)-count,
               all_acknowledged_rows_match=True,levels=[(l["clients"],l["calls"],len(l["errors"])) for l in levels])
    (folder/"verified.json").write_text(json.dumps(proof,indent=2))
    print(proof,flush=True)
