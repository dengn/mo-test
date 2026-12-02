"""Scale retained relational rows independently from application write throughput."""
import datetime
import hashlib
import json
import sys
import time

import pymysql
from memos_app import ROOT, forbid_sqlite, manager
from memos_pressure import resources, store
from testdb import create

def ids(i):
    return f"volume{i:09}"

def verify(m,n):
    start=time.monotonic()
    rows=m.list_users()
    seen={r.user_id for r in rows}
    assert len(rows)==n+1 and "root" in seen
    for r in rows:
        if r.user_id=="root": continue
        assert r.user_name=="量"+r.user_id and r.role.name=="USER" and r.is_active
    for i in (0,n//2,n-1):
        key=ids(i)
        assert key in seen
        cubes=m.get_user_cubes(key)
        assert len(cubes)==1 and cubes[0].owner_id==key and cubes[0].cube_path=="目录/"+key
    return time.monotonic()-start

def run(db):
    out=ROOT/"results"/db
    out.mkdir()
    create(db)
    sys.addaudithook(forbid_sqlite)
    m=manager(db)
    levels=[]
    made=0
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=db) as conn:
        with conn.cursor() as c:
            for target in (1000,10000,100000,500000,1000000,5000000):
                start=time.monotonic()
                while made<target and time.monotonic()-start<60:
                    resources()
                    end=min(made+500,target)
                    keys=[ids(i) for i in range(made,end)]
                    stamp=datetime.datetime(2026,1,2,3,4,5,123456)
                    c.executemany("INSERT INTO users(user_id,user_name,role,created_at,updated_at,is_active) VALUES (%s,%s,%s,%s,%s,1)",[(k,"量"+k,"USER",stamp,stamp) for k in keys])
                    c.executemany("INSERT INTO cubes(cube_id,cube_name,cube_path,owner_id,created_at,updated_at,is_active) VALUES (%s,%s,%s,%s,%s,%s,1)",[(k,"库"+k,"目录/"+k,k,stamp,stamp) for k in keys])
                    c.executemany("INSERT INTO user_cube_association(user_id,cube_id,created_at) VALUES (%s,%s,%s)",[(k,k,stamp) for k in keys])
                    conn.commit()
                    made=end
                bulk_s=time.monotonic()-start
                scan_s=verify(m,made)
                counts={}
                for table in ("users","cubes","user_cube_association","user_configs"):
                    c.execute(f"SELECT COUNT(*) FROM {table}")
                    counts[table]=c.fetchone()[0]
                assert list(counts.values())==[made+1,made,made,0],counts
                levels.append(dict(target=target,retained=made,bulk_seconds=bulk_s,full_scan_seconds=scan_s,counts=counts))
                store(out/"volume.json",levels)
                print(json.dumps(levels[-1]),flush=True)
                if made<target or scan_s>=60:break
    m.close()
    m=manager(db)
    store(out/"volume-cold.json",dict(retained=made,full_scan_seconds=verify(m,made)))
    m.close()

if __name__=="__main__":
    run(sys.argv[1])
