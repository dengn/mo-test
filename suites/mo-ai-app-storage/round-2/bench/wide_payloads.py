"""Validate targeted column migrations using the archived application, Unicode data and fresh readback."""
import concurrent.futures,datetime,fcntl,hashlib,json,os,re,subprocess,sys,time,traceback,uuid
from pathlib import Path
R=Path(__file__).resolve().parents[1]
def dump(path,obj):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,indent=2,ensure_ascii=False))
    tmp.replace(path)
def q(name):
    return chr(96)+name.replace(chr(96),chr(96)*2)+chr(96)
def data(key,width):
    return key+' 茶 🪶 '+('a'*width)
def lengths(db,reviewed_fulltext=False):
    from deep_case import sql
    rows={}
    with sql(db) as c,c.cursor() as cur:
        cur.execute('SHOW TABLES')
        for (tbl,) in cur.fetchall():
            cur.execute('SHOW FULL COLUMNS FROM '+q(tbl))
            fields=[col[0].lower() for col in cur.description]
            cols=[dict(zip(fields,row)) for row in cur.fetchall()]
            cur.execute('SHOW INDEX FROM '+q(tbl))
            fields=[col[0].lower() for col in cur.description]
            indexes={}
            for row in cur.fetchall():
                column=row[fields.index('column_name')]
                indexes.setdefault(column,set()).add(str(row[fields.index('index_type')]).upper())
            for col in cols:
                rawtype=str(col['type']).lower()
                kinds=indexes.get(col['field'],set())
                if kinds and not (reviewed_fulltext and (tbl,col['field'])==('tools','text') and kinds=={'FULLTEXT'}):continue
                if not re.fullmatch(r'(?:text|blob|varchar\(\d+\)|varbinary\(\d+\))',rawtype):continue
                cur.execute('SELECT MAX(OCTET_LENGTH('+q(col['field'])+')) FROM '+q(tbl))
                rows[tbl,col['field']]={'max':cur.fetchone()[0] or 0,'type':rawtype}
    return rows
def patch(db,before,after):
    from deep_case import sql
    statements=[]
    with sql(db) as c,c.cursor() as cur:
        for field,val in after.items():
            if val['max']-before.get(field,{}).get('max',0)<500:continue
            tbl,col=field
            cur.execute('SHOW CREATE TABLE '+q(tbl))
            ddl=cur.fetchone()[1]
            line=next((l.strip().rstrip(',') for l in ddl.splitlines() if l.strip().startswith(q(col)+' ')),None)
            if not line:raise ValueError(('column definition unavailable',tbl,col))
            improved='MEDIUMBLOB' if re.match(r'(?:blob|varbinary)',val['type']) else 'MEDIUMTEXT'
            pattern='^'+re.escape(q(col))+r'\s+'+re.escape(val['type'])+r'(?=\s|$)'
            rewritten,count=re.subn(pattern,lambda _:q(col)+' '+improved,line,count=1,flags=re.I)
            if count!=1:raise ValueError(('unrecognized column definition',tbl,col,line))
            statements.append('ALTER TABLE '+q(tbl)+' MODIFY COLUMN '+rewritten)
        for stmt in statements:cur.execute(stmt)
    return statements
def child(key,stage,out,db,snapshot):
    sys.path.insert(0,str(snapshot/'harness'))
    sys.path.insert(1,str(R/'deps'))
    from application import Client
    os.environ['X50_RUN_DIR']=str(out);os.environ['X50_SOURCE_ROOT']=str(snapshot/'source')
    os.chdir(out)
    manifest=json.loads((snapshot/'source/case.json').read_bytes())
    client=Client(manifest,'target',db)
    def expected(k,v):return client.expected(k,v) if hasattr(client,'expected') else v
    if stage=='load':
        h=client.write('small',data('small',32))
        assert client.read(h)==expected('small',data('small',32))
        short=lengths(db,key=='tinyctx')
        mid=client.write('medium',data('medium',1024))
        assert client.read(mid)==expected('medium',data('medium',1024))
        medium=lengths(db,key=='tinyctx')
        ddl=patch(db,short,medium)
        (out/'migration.sql').write_text(';\n'.join(ddl)+(';\n' if ddl else ''))
        assert client.read(h)==expected('small',data('small',32))
        assert client.read(mid)==expected('medium',data('medium',1024))
        receipts=[]
        with (out/'receipts.jsonl').open('x',buffering=1) as journal:
            def write(i):
                k='wide_'+str(i)
                v=data(k,131072)
                h=client.write(k,v)
                assert client.read(h)==expected(k,v)
                return {'k':k,'width':131072,'h':h}
            for width in [1,2,4]:
                with concurrent.futures.ThreadPoolExecutor(width) as pool:
                    for rec in pool.map(write,range(len(receipts),len(receipts)+width)):
                        journal.write(json.dumps(rec,ensure_ascii=False)+'\n');receipts.append(rec)
        return
    check=[json.loads(l) for l in (out/'receipts.jsonl').read_text().splitlines()]
    assert len(check)==7
    for row in check:
        k=row['k'];v=data(k,row['width'])
        assert client.read(row['h'])==expected(k,v)
    dump(out/'cold.json',{'pid':os.getpid(),'recovered':len(check),'bytes_per_input':len(data('wide_0',131072).encode()),'concurrency':[1,2,4]})
def run():
    from deep_case import guard,newdb
    bucket=R/'results/wide-payloads';bucket.mkdir(exist_ok=True)
    for mark in sorted((R/'projects').glob('*/verified.json')):
        project=mark.parent;v=json.loads(mark.read_bytes())
        only=os.environ.get('X50_WIDE_KEYS','').split(',')
        if only!=[''] and project.name not in only:continue
        snapshot=project/'runs'/v['run']
        if not (snapshot/'source').exists():continue
        original=json.loads((snapshot/'functional/functional.json').read_bytes())
        reference=json.loads((snapshot/'reference/reference.json').read_bytes())
        if not any('error' in val and k in reference and 'error' not in reference[k] for k,val in original.items()):continue
        dest=bucket/project.name/v['run'];dest.mkdir(parents=True,exist_ok=True)
        if (dest/'status.json').exists():continue
        with (R/'results/.load.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            if (dest/'status.json').exists():continue
            guard()
            status={'repository':v['project'],'engine':v['engine']['commit'],'narrow_run':v['run']}
            tag=uuid.uuid4().hex[:8];out=dest/tag;out.mkdir()
            db='x50_wide_'+project.name+'_'+tag;newdb(db)
            py=R/'envs'/project.name/'bin/python'
            env=dict(os.environ,X50_ROOT=str(R),OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',HF_HUB_OFFLINE='1',OTEL_SDK_DISABLED='true')
            try:
                with (out/'run.log').open('w') as log:
                    for phase in ('load','cold'):
                        subprocess.run([str(py if py.is_file() else sys.executable),str(Path(__file__).resolve()),project.name,phase,str(out),db,str(snapshot)],env=env,check=True,timeout=160,stdout=log,stderr=log)
                status.update(passed=True,recovered=json.loads((out/'cold.json').read_bytes())['recovered'])
            except (subprocess.SubprocessError,OSError) as exc:status.update(passed=False,error=str(exc))
            status.update(path=str(out.relative_to(R)),db=db)
            dump(dest/'status.json',status)
            print(project.name,status['passed'],flush=True)
if __name__=='__main__':
    if len(sys.argv)>1:child(sys.argv[1],sys.argv[2],Path(sys.argv[3]),sys.argv[4],Path(sys.argv[5]))
    else:run()
