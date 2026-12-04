"""Time mixed-size business requests and compare all results with a fresh process and SQLite."""
import concurrent.futures as futures
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / 'results'
SIZES = (1024, 16384, 131072)

def read(file):
    return json.loads(file.read_bytes())

def save(path, value):
    with path.with_suffix('.tmp').open('w') as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
    path.with_suffix('.tmp').replace(path)

def message(key, width):
    return key+' 茶 🪶 '+('real-application-message/' * (width // 25 + 1))[:width]

def child(stage, snap, dest, database):
    sys.path.insert(0, str(snap/'harness'))
    sys.path.insert(1, str(ROOT/'deps'))
    from application import Client
    os.environ.update(X50_RUN_DIR=str(dest), X50_SOURCE_ROOT=str(snap/'source'))
    os.chdir(dest)
    case=read(snap/'source/case.json')
    client=Client(case, 'reference' if stage=='reference' else 'target', database)
    def check(key,width,handle):
        value=message(key,width)
        output=client.read(handle)
        assert output==client.expected(key,value),key
        return hashlib.sha256(output.encode()).hexdigest()
    if stage=='cold':
        rows=read(dest.parent/'load/receipts.json')
        expected=read(dest.parent/'reference/receipts.json')
        matched=[]
        for rec,ref in zip(rows,expected,strict=True):
            digest=check(rec['key'],rec['width'],rec['handle'])
            assert ref['key']==rec['key'] and ref['sha256']==rec['sha256']==digest
            matched.append(digest)
        save(dest/'verified.json',dict(pid=os.getpid(),recovered=len(matched),digests=matched))
        return
    if stage=='load' and (dest.parent/'migration.sql').exists():
        from deep_case import sql
        with sql(database) as conn,conn.cursor() as cur:
            for line in (dest.parent/'migration.sql').read_text().splitlines():
                if line.strip():cur.execute(line.rstrip(';'))
    rows=[]
    levels=[]
    def operation(task):
        key,width=task
        start=time.monotonic()
        handle=client.write(key,message(key,width))
        digest=check(key,width,handle)
        return dict(key=key,width=width,handle=handle,sha256=digest,seconds=time.monotonic()-start)
    for workers in [1,4,8]:
        tasks=[(f'size_{workers}_{i}',SIZES[i%3]) for i in range(2*workers+1)]
        start=time.monotonic()
        if stage=='reference':
            result=[operation(task) for task in tasks]
        else:
            with futures.ThreadPoolExecutor(workers) as pool:
                result=list(pool.map(operation,tasks))
        elapsed=time.monotonic()-start
        rows.extend(result)
        levels.append(dict(clients=(1 if stage=='reference' else workers),items=len(tasks),seconds=elapsed,payload_bytes=sum(len(message(k,w).encode()) for k,w in tasks),business_write_and_read_per_second=len(tasks)/elapsed))
        save(dest/'receipts.json',rows)
        save(dest/'levels.json',levels)
    save(dest/'process.json',dict(pid=os.getpid(),completed=datetime.datetime.now(datetime.timezone.utc).isoformat()))

def run_case(key,record):
    project=ROOT/'projects'/key
    snap=project/'runs'/record['run']
    folder=RESULTS/'size-mix'/key/record['run']
    folder.mkdir(exist_ok=True,parents=True)
    if (folder/'status.json').is_file():return
    source=read(snap/'reference/reference.json')
    target=read(snap/'functional/functional.json')
    if any('error' in entry for entry in source.values()):
        save(folder/'status.json',dict(skipped=True,reason='upstream reference has its own size limit',reference=source))
        return
    migration=None
    if any('error' in entry for entry in target.values()):
        wide=RESULTS/'wide-payloads'/key/record['run']/'status.json'
        if not wide.is_file():return
        w=read(wide)
        if not w['passed']:
            save(folder/'status.json',dict(skipped=True,reason='native width migration failed',evidence=w['path']))
            return
        migration=ROOT/w['path']/'migration.sql'
    tag=uuid.uuid4().hex[:8]
    dest=folder/tag
    dest.mkdir()
    database='x200_size_'+key+'_'+tag
    python=ROOT/'envs'/key/'bin/python'
    python=python if python.is_file() else Path(sys.executable)
    env=dict(os.environ,OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',OTEL_SDK_DISABLED='true',HF_HUB_OFFLINE='1',X50_ROOT=str(ROOT))
    if migration:(dest/'migration.sql').write_bytes(migration.read_bytes())
    status=dict(case=key,main_run=record['run'],path=str(dest.relative_to(ROOT)),database=database,commit=record['engine']['commit'])
    def execute(stage):
        stage_dir=dest/stage
        stage_dir.mkdir()
        with (stage_dir/'run.log').open('w') as output:
            subprocess.run([str(python),__file__,stage,str(snap),str(stage_dir),database],env=env,stdout=output,stderr=output,timeout=240,check=True)
    try:
        execute('reference')
        with (RESULTS/'.load.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            from deep_case import guard,newdb
            guard()
            newdb(database)
            execute('load')
            execute('cold')
            from deep_case import counts
            status['native_tables']=counts(database)
            assert sum(status['native_tables'].values())>0
        status['passed']=True
        status['recovered']=read(dest/'cold/verified.json')['recovered']
        assert status['recovered']==29
    except (OSError,subprocess.SubprocessError,AssertionError) as exc:
        status.update(passed=False,error=repr(exc))
    save(folder/'status.json',status)
    print(key,status.get('passed'),flush=True)

def follow():
    prevent=(RESULTS/'.size-follow.lock').open('a')
    fcntl.flock(prevent,fcntl.LOCK_EX|fcntl.LOCK_NB)
    while True:
        marks=sorted((ROOT/'projects').glob('*/verified.json'))
        for mark in marks:run_case(mark.parent.name,read(mark))
        if len(marks)==50 and all((RESULTS/'size-mix'/p.parent.name/read(p)['run']/'status.json').is_file() for p in marks):return
        time.sleep(15)

if __name__=='__main__':
    if len(sys.argv)>1:child(sys.argv[1],Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4])
    else:follow()
