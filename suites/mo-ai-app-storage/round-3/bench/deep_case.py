"""Compare upstream and target business APIs, then measure isolated concurrency and capacity."""
import argparse, concurrent.futures as cf, datetime, fcntl, hashlib, itertools, json, math, os, pathlib, random, shutil, statistics, subprocess, sys, threading, time, traceback, uuid
import pymysql
from application import Client
R=pathlib.Path(os.environ.get('X50_ROOT',pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(R/'deps'))
LIVE=json.loads((R/'results/live-build.json').read_bytes())
def save(p,d):
 t=p.with_suffix('.tmp');t.write_text(json.dumps(d,ensure_ascii=False,indent=2));t.replace(p)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def sql(db=None):
 c=pymysql.connect(host='127.0.0.1',port=16061,user='root',password='111',database=db,autocommit=True)
 with c.cursor() as cur:
  cur.execute('SELECT git_version(),UNIX_TIMESTAMP(build_version())')
  short,stamp=cur.fetchone()
  if len(short)<7 or not LIVE['commit'].startswith(short) or int(stamp)!=LIVE['build_epoch']:raise RuntimeError('Unexpected SQL build')
 return c
def newdb(name):
 with sql() as c,c.cursor() as cur:cur.execute('CREATE DATABASE `'+name+'`')
def counts(db):
 with sql(db) as c,c.cursor() as cur:
  cur.execute('SHOW FULL TABLES');rows={}
  for table,kind in cur.fetchall():
   if kind=='BASE TABLE':
    cur.execute('SELECT COUNT(*) FROM `'+table.replace('`','``')+'`');rows[table]=cur.fetchone()[0]
  return rows
def args_for(key,cmd,out,db):
 python=R/'envs'/key/'bin/python'
 return [str(python) if python.is_file() else sys.executable,str(out.parent/'harness/deep_case.py'),key,cmd,str(out),db]
def payload(n,width=96):
 prefix=f'{n} / 茶 🪶 / '
 return prefix+('abcdefghijklmnopqrstuvwxyz'*(width//26+1))[:width]
def limits():
 s=pathlib.Path('/sys/fs/cgroup')
 stats=dict((v[0],int(v[1])) for l in (s/'memory.stat').read_text().splitlines() if (v:=l.split()))
 ram=int((s/'memory.max').read_text())-int((s/'memory.current').read_text())+max(0,min(stats['file']-stats.get('shmem',0),stats['active_file']+stats['inactive_file'])-stats['file_dirty']-stats['file_writeback'])
 return {'free_disk':shutil.disk_usage(R).free,'memory_headroom':ram}
def guard():
 a=limits()
 if min(a.values())<2*(1<<30):raise RuntimeError('Host reserve reached: '+str(a))
def assignment(row,case,mode,target,out):
 key=case['key'];os.environ['X50_RUN_DIR']=str(out)
 os.chdir(out)
 client=Client(case,'reference' if mode=='reference' else 'target',target)
 if mode in ('reference','functional'):
  result={}
  for i,sz in enumerate([16,1024,16384,131072]):
   k=f'fixture_{i}';v=payload(i,sz)
   try:
    h=client.write(k,v);got=client.read(h);assert got==client.expected(k,v)
    result[k]={'bytes':len(v.encode()),'sha256':hashlib.sha256(got.encode()).hexdigest()}
   except Exception as e:
    if i<2:raise
    result[k]={'bytes':len(v.encode()),'error':repr(e)[:450]};break
  save(out/(mode+'.json'),result);return
 if mode=='cold':
  rows=[json.loads(s) for s in (out/'journal.jsonl').read_text().splitlines()]
  assert rows and len({r[0] for r in rows})==len(rows)
  def check(r):
   n,h=r
   got=client.read(h)
   if got!=client.expected(f'item_{n}',payload(n)):raise AssertionError((n,str(got)[:80]))
  progress=out/'cold-progress.json'
  save(progress,{'checked':0,'total':len(rows),'pid':os.getpid()})
  with cf.ThreadPoolExecutor(max_workers=8) as pool:
   pending=set(pool.submit(check,row) for row in rows)
   checked=0
   while pending:
    finished,pending=cf.wait(pending,timeout=60,return_when=cf.FIRST_COMPLETED)
    if not finished:
     save(out/'stalled-readback.json',{'checked':checked,'remaining':len(pending),'timeout_seconds':60})
     os._exit(75)
    for result in finished:result.result()
    previous=checked
    checked+=len(finished)
    if checked//50>previous//50 or not pending:save(progress,{'checked':checked,'total':len(rows),'pid':os.getpid()})
  save(out/'cold.json',dict(pid=os.getpid(),verified=len(rows),database=target,journal_sha256=sha(out/'journal.jsonl')));return
 seed=[];levels=[];counter=itertools.count(1);prng=random.Random(719);accepted=0;errors=[];lock=threading.Lock()
 with (out/'journal.jsonl').open('x',buffering=1) as j:
  def operation(op):
   nonlocal accepted
   start=time.monotonic()
   if op=='write':
    n=next(counter);h=client.write(f'item_{n}',payload(n))
    with lock:
     j.write(json.dumps([n,h],ensure_ascii=False)+'\n');accepted+=1
     if len(seed)<2048:seed.append((n,h))
   else:
    with lock:n,h=prng.choice(seed)
    if client.read(h)!=client.expected(f'item_{n}',payload(n)):raise AssertionError('Incorrect warm read '+str(n))
   return (time.monotonic()-start)*1000
  def level(profile,workers,seconds,total=None):
   guard();durations=[];errs=[];failed=0;beg=time.monotonic()
   def lane(index):
    nonlocal failed
    ack=[];attempt=0
    while (total is None and (attempt==0 or time.monotonic()-beg<seconds)) or (total is not None and index+attempt*workers<total):
     op=profile if profile!='mixed' else ('read' if (index+attempt)%2==0 else 'write')
     try:ack.append(operation(op))
     except Exception as e:
      with lock:
       failed+=1
       if len(errs)<3:errs.append(repr(e)[:600])
      break
     attempt+=1
    return ack
   with cf.ThreadPoolExecutor(max_workers=workers) as pool:
    for data in pool.map(lane,range(workers)):durations.extend(data)
   elapsed=time.monotonic()-beg;durations.sort()
   rec=dict(profile=profile,clients=workers,acks=len(durations),errors=failed,examples=errs,seconds=elapsed,ops_s=len(durations)/elapsed,p95_ms=durations[math.ceil(.95*len(durations))-1] if durations else None,**limits())
   levels.append(rec);save(out/'levels.json',levels);return rec
  if mode=='shared':
   for _ in range(8):operation('write')
   for profile in ('read','write','mixed'):
    best=0;stalled=0
    for w in (1,2,4,8,16,32,64,128):
     r=level(profile,w,1.5)
     stalled=stalled+1 if r['ops_s']<=best*1.08 else 0;best=max(best,r['ops_s'])
     if r['errors'] or (w>=16 and stalled>=2) or w==128:
      r['stop']='observed application/DB error' if r['errors'] else ('client ceiling of 128' if w==128 else 'two successive levels within 8% of prior peak');break
    save(out/'levels.json',levels)
   best=max((r for r in levels if r['profile']=='mixed' and not r['errors'] and r['acks']),key=lambda r:r['ops_s'])
   r=level('mixed',best['clients'],8);r['sustained']=True
  elif mode=='capacity':
   start=time.monotonic();goal=32;width=4;bound=None
   while not bound:
    r=level('write',width,0,goal-accepted);r['target_keys']=goal;r['acked_keys']=accepted
    if r['errors']:
     if width>1:width=max(1,width//2)
     else:bound='application or DB error at one writer'
    elif time.monotonic()-start>=40:bound='40-second insertion window at a completed capacity level'
    elif goal>=8192:bound='per-case retained-key budget of 8192'
    else:goal*=2
    if bound:r['stop']=bound
    save(out/'levels.json',levels)
   if accepted<1:raise ValueError('no capacity writes')
  else:raise ValueError(mode)
  j.flush();os.fsync(j.fileno())
 save(out/'levels.json',levels)
def run(key,root,case):
 tag=uuid.uuid4().hex[:8];out=root/'runs'/tag;out.mkdir(parents=True);db='x200_'+key+'_'+tag
 evidence={}
 os.environ['X50_ROOT']=str(R)
 snapshot=out/'harness';snapshot.mkdir()
 for n in ('application.py','deep_case.py','mo_dbapi.py'):shutil.copyfile(R/'bench'/n,snapshot/n)
 project_snapshot=out/'source';project_snapshot.mkdir()
 for n in ('upstream','adapted'):
  shutil.copytree(root/n,project_snapshot/n,ignore=shutil.ignore_patterns('__pycache__','*.sqlite','*.pyc','*.db'))
 for n in ('driver.py','case.json','matrixone.patch'):
  if (root/n).is_file():shutil.copyfile(root/n,project_snapshot/n)
 os.environ['X50_SOURCE_ROOT']=str(project_snapshot)
 try:
  for phase in ('reference','functional','shared','capacity'):
   d=out/phase;d.mkdir();(d/'data').mkdir();name=db+'_'+phase
   if phase!='reference':newdb(name)
   with (d/'run.log').open('w') as log:
    subprocess.run(args_for(key,phase,d,name),stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1800)
    if phase in ('shared','capacity'):
     subprocess.run(args_for(key,'cold',d,name),stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1800)
   if phase!='reference':
    tables=counts(name);assert sum(tables.values())>0
    save(d/'native-tables.json',tables)
   if phase=='functional':
    ref=json.loads((out/'reference/reference.json').read_bytes());got=json.loads((d/'functional.json').read_bytes())
    for k in ['fixture_0','fixture_1']:assert ref[k]==got[k]
    for k,v in got.items():
     if 'error' not in v:assert v==ref[k]
   if phase in ('shared','capacity'):
    levels=json.loads((d/'levels.json').read_bytes());cold=json.loads((d/'cold.json').read_bytes())
    if phase=='shared':
     for profile in ['read','write','mixed']:
      assert any(z['profile']==profile and z['clients']>=2 and z['acks']>0 and not z['errors'] for z in levels)
      assert any(z['profile']==profile and z.get('stop') for z in levels)
    else:assert any(z.get('stop') for z in levels) and sum(not z['errors'] for z in levels)>=2
    evidence[phase]=dict(recovered=cold['verified'],levels=len(levels),errors=sum(z['errors'] for z in levels),journal=cold['journal_sha256'])
  record=dict(project=case['repository'],app_commit=case['commit'],source_sha256=case['adapted_sha256'],engine=LIVE,run=tag,phases=evidence,completed=datetime.datetime.now(datetime.timezone.utc).isoformat(),harness={p.name:sha(p) for p in snapshot.glob('*.py') if p.name in ['application.py','deep_case.py','mo_dbapi.py']})
  if not (R/'results/harness').is_dir():(R/'results/harness').mkdir(exist_ok=True)
  for n,h in record['harness'].items():
   dest=R/'results/harness'/(h+'.py')
   if not dest.exists():shutil.copyfile(snapshot/n,dest)
  save(root/'verified.json',record);print(key,'verified',evidence,flush=True)
 except Exception:
  save(out/'failure.json',{'trace':traceback.format_exc()});raise
if __name__=='__main__':
 key=sys.argv[1];root=R/'projects'/key;case=json.loads((pathlib.Path(os.environ['X50_SOURCE_ROOT'])/'case.json' if len(sys.argv)>2 and 'X50_SOURCE_ROOT' in os.environ and (pathlib.Path(os.environ['X50_SOURCE_ROOT'])/'case.json').exists() else root/'case.json').read_bytes())
 if len(sys.argv)>2:assignment(None,case,sys.argv[2],sys.argv[4],pathlib.Path(sys.argv[3]))
 else:
  with (R/'results/.load.lock').open('a') as lock:
   fcntl.flock(lock,fcntl.LOCK_EX)
   if not (root/'verified.json').exists() or os.environ.get('X50_RECHECK')==key:run(key,root,case)
