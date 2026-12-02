import json,re,os,hashlib,subprocess
from pathlib import Path
import pymysql
root=Path(__file__).resolve().parents[1]
v=json.loads(subprocess.check_output([str(root/'venv/bin/python'),str(root/'bench/main_ready.py')],text=True))
name="native_ragflow_"+v['sha'][:8]+os.environ.get("RAGFLOW_CASE_TRY","")
out=root/"results"/name;out.mkdir()
tests=re.findall(r'^func (TestChatSessionDAO\w+)\(', (root/'sources/ragflow/internal/dao/chat_session_test.go').read_text(),re.M)
assert tests
with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as db,db.cursor() as cur:
    for t in tests:cur.execute(f'CREATE DATABASE `{name}_{hashlib.sha256(t.encode()).hexdigest()[:12]}`')
results={}
for kind in ('reference','matrixone'):
    env=dict(os.environ);env.pop('RAGFLOW_MATRIXONE_TEST_PREFIX',None)
    if kind=='matrixone':env['RAGFLOW_MATRIXONE_TEST_PREFIX']=name
    with (out/(kind+'.log')).open('w') as log:
        r=subprocess.run(['bash',str(root/'bench/run_ragflow.sh')],env=env,cwd=root,stdout=log,stderr=subprocess.STDOUT,timeout=600)
    events=[json.loads(line) for line in (out/(kind+'.log')).read_text().splitlines() if line.startswith('{"Time"')]
    passed={e.get('Test') for e in events if e.get('Action')=='pass'}
    missed=[t for t in tests if t not in passed]
    results[kind]=dict(expected=tests,missing=missed,exit=r.returncode)
    (out/'tests.json').write_text(json.dumps(results,indent=2))
    if r.returncode!=0 or missed:raise RuntimeError((kind,r.returncode,missed))
(out/'verified.json').write_text(json.dumps(dict(project='ragflow',build=v['sha'],scope='Upstream Go chat-session DAO tests, including filters, search, order, pagination and updates; run on SQLite and MatrixOne.',cases=tests),indent=2))
