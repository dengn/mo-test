"""Measure where the application silently loses a history write with its original TEXT schema."""
import fcntl
import itertools
import json
import os
from pathlib import Path
import sqlite3
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]
def run():
    from deep_case import newdb,sql,guard
    mark=json.loads((ROOT/'projects/chiken/verified.json').read_bytes())
    snapshot=ROOT/'projects/chiken/runs'/mark['run']
    sys.path.insert(0,str(snapshot/'harness'))
    sys.path.insert(1,str(ROOT/'deps'))
    from application import Client
    folder=ROOT/'results/chiken-boundary'
    folder.mkdir(exist_ok=True)
    with (ROOT/'results/.load.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if (folder/'report.json').exists():return
        guard()
        tag=uuid.uuid4().hex[:8]
        db='x200_boundary_chiken_'+tag
        newdb(db)
        work=folder/tag
        work.mkdir()
        os.environ.update(X50_SOURCE_ROOT=str(snapshot/'source'),X50_RUN_DIR=str(work),X50_ROOT=str(ROOT))
        case=json.loads((snapshot/'source/case.json').read_bytes())
        ref=Client(case,'reference',db)
        target=Client(case,'target',db)
        next_id=itertools.count()
        rows=[]
        def probe(unit,n):
            k=f'msg_{next(next_id):05d}'
            payload=unit*n
            ref.write(k,payload)
            assert ref.read(k)==payload
            with sqlite3.connect(work/'reference.sqlite') as conn:
                reference_size=conn.execute('SELECT length(cast(message AS blob)) FROM message_store WHERE session_id=?',(k,)).fetchone()[0]
            h=target.write(k,payload)
            assert h==k
            msgs=target.driver.s.get_messages(k)
            with sql(db) as conn,conn.cursor() as cur:
                cur.execute('SELECT COUNT(*),MAX(OCTET_LENGTH(message)) FROM message_store WHERE session_id=%s',(k,))
                count,native_size=cur.fetchone()
            assert count in (0,1) and len(msgs)==count
            if count:assert msgs[0].content==payload and native_size==reference_size
            result=dict(unit=unit,repetitions=n,input_bytes=len(payload.encode()),serialized_bytes=reference_size,app_write_returned_normally=True,native_rows=count,read_messages=len(msgs))
            rows.append(result)
            return result
        bounds=[]
        for unit in ('a','茶🪶'):
            lower,upper=0,140000
            assert probe(unit,lower)['native_rows'] and not probe(unit,upper)['native_rows']
            while lower+1<upper:
                mid=(lower+upper)//2
                if probe(unit,mid)['native_rows']:lower=mid
                else:upper=mid
            last,first=probe(unit,lower),probe(unit,upper)
            assert last['serialized_bytes']<=65535<first['serialized_bytes']
            bounds.append(dict(last=last,first=first))
        wide=json.loads((ROOT/'results/wide-payloads/chiken'/mark['run']/'status.json').read_bytes())
        ddl=(ROOT/wide['path']/'migration.sql').read_text()
        with sql(db) as conn,conn.cursor() as cur:cur.execute(ddl.rstrip().rstrip(';'))
        migrated=[probe(bound['first']['unit'],bound['first']['repetitions']) for bound in bounds]
        assert all(r['native_rows']==1 for r in migrated)
        (work/'probes.json').write_text(json.dumps(rows,indent=2,ensure_ascii=False))
        report=dict(engine=mark['engine']['commit'],application=mark['app_commit'],database=db,primary_test=mark['run'],source=snapshot.relative_to(ROOT).as_posix(),probes=(work/'probes.json').relative_to(ROOT).as_posix(),bounds=bounds,migrated=migrated,migration=ddl.strip(),attribution='Column width is enforced. Application catches the driver error and returns normally. Same messages persist with MEDIUMTEXT.')
        (folder/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False))
        print('Boundary verified:',[(r['last']['serialized_bytes'],r['first']['serialized_bytes']) for r in bounds],flush=True)
if __name__=='__main__':run()
