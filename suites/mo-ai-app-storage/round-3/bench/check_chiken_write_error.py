"""Exercise an optional application fix so rejected writes are visible to the caller."""
import difflib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid
ROOT=Path(__file__).resolve().parents[1]
def read(p):return json.loads(p.read_bytes())
def test(stage,out,db):
    boundary=read(ROOT/'results/chiken-boundary/report.json')
    sys.path.insert(0,str(ROOT/boundary['source']/'harness'))
    sys.path.insert(1,str(ROOT/'deps'))
    os.environ['X50_ROOT']=str(ROOT)
    from application import Client
    from deep_case import sql
    os.environ.update(X50_SOURCE_ROOT=str(out/'source'),X50_RUN_DIR=str(out),X50_ROOT=str(ROOT))
    client=Client(read(out/'source/case.json'),'target',db)
    bad=boundary['bounds'][0]['first']['repetitions']
    if stage=='cold':
        assert client.read('accepted')=='a'*bad
        with sql(db) as conn,conn.cursor() as cur:
            cur.execute('SELECT session_id,COUNT(*) FROM message_store GROUP BY session_id')
            assert tuple(cur.fetchall())==(('accepted',1),)
        (out/'cold.json').write_text(json.dumps(dict(pid=os.getpid(),rows=1,full_input_read_back=bad)))
        return
    try:client.write('rejected','a'*bad)
    except Exception as exc:
        e=getattr(exc,'orig',exc)
        assert e.args[0]==1406 and '65535' in str(e)
        (out/'exception.json').write_text(json.dumps(dict(pid=os.getpid(),error_type=type(exc).__name__,error_code=e.args[0],caller_observed_exception=True)))
    else:raise AssertionError('caller did not observe the rejected write')
    with sql(db) as conn,conn.cursor() as cur:
        cur.execute('SELECT COUNT(*) FROM message_store');assert cur.fetchone()[0]==0
        cur.execute(boundary['migration'].rstrip(';'))
    client.write('accepted','a'*bad)
    assert client.read('accepted')=='a'*bad
def main():
    from deep_case import guard,newdb
    boundary=read(ROOT/'results/chiken-boundary/report.json')
    folder=ROOT/'results/chiken-boundary'
    with (ROOT/'results/.load.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if (folder/'fix.json').exists():return
        tag=uuid.uuid4().hex[:8];db='x200_chiken_explicit_'+tag
        out=folder/('fix-'+tag);out.mkdir()
        src=ROOT/boundary['source']/'source'
        shutil.copytree(src,out/'source',ignore=shutil.ignore_patterns('__pycache__'))
        manifest=read(src/'case.json');module=manifest['module']
        path=out/'source/adapted'/module
        old=path.read_text();new=old
        for fragment in ('Failed to add message for session','Failed to save messages for session'):
            line=next(x for x in new.splitlines() if 'logger.error' in x and fragment in x)
            new=new.replace(line,line+'\n            raise')
        (out/'propagate-writes.patch').write_text(''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),fromfile='a/'+module,tofile='b/'+module)))
        path.write_text(new)
        guard();newdb(db)
        with (out/'run.log').open('w') as log:
            for stage in ('load','cold'):
                subprocess.run([sys.executable,__file__,stage,str(out),db],check=True,stdout=log,stderr=log,timeout=70)
        result=dict(database=db,engine=boundary['engine'],application=boundary['application'],path=str(out.relative_to(ROOT)),patched_file_sha256=hashlib.sha256(new.encode()).hexdigest(),exception=read(out/'exception.json'),cold=read(out/'cold.json'),patch='propagate-writes.patch')
        (folder/'fix.json').write_text(json.dumps(result,indent=2))
        print('Verified explicit error return and post-migration persistence',flush=True)
if __name__=='__main__':
    if len(sys.argv)>1:test(sys.argv[1],Path(sys.argv[2]),sys.argv[3])
    else:main()
