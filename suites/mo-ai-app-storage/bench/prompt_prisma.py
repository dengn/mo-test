import contextlib
import json
import os
from pathlib import Path
import subprocess
from urllib.parse import quote

import pymysql
import sqlparse
from sqlalchemy.engine import make_url

def replay(project,url,out,kind):
    root=Path(__file__).resolve().parents[1]
    kit=root/("npm-"+project)/kind
    cli=root/"npm-prisma5/node_modules/.bin/prisma"
    db=make_url(url)
    with contextlib.ExitStack() as stack:
        if kind=="postgres":
            os.environ["XDG_RUNTIME_DIR"]=str(out)
            from pgserver import get_server
            pg= get_server(out/"pg-ref",cleanup_mode="stop")
            stack.callback(pg.cleanup)
            info=pg.get_postmaster_info()
            dsn="postgresql://postgres@localhost/postgres?host="+quote(str(info.socket_dir),safe="")
        else:
            dsn=db.set(drivername="mysql").render_as_string(hide_password=False)
        receipt=out/(kind+"-service.json")
        env=dict(os.environ,DATABASE_URL=dsn,POSTGRES_PRISMA_URL=dsn,POSTGRES_URL_NON_POOLING=dsn,PEZZO_MATRIXONE_URL=dsn,LANGTRACE_MATRIXONE_URL=dsn,PROMPT_CASE_RECEIPT=str(receipt),PRISMA_HIDE_UPDATE_MESSAGE="1",RAYON_NUM_THREADS="2",TOKIO_WORKER_THREADS="2",TS_NODE_SKIP_PROJECT="true",TS_NODE_COMPILER_OPTIONS=json.dumps({"module":"commonjs","moduleResolution":"node","target":"ES2022","experimentalDecorators":True,"emitDecoratorMetadata":True,"esModuleInterop":True}))
        schema=kit/"schema.prisma"
        if kind=="postgres":
            subprocess.run([cli,"db","push","--skip-generate","--schema",schema],env=env,cwd=kit,check=True,timeout=100)
        else:
            ddl=subprocess.check_output([cli,"migrate","diff","--from-empty","--to-schema-datamodel",schema,"--script"],text=True,env=env,cwd=kit,timeout=90).replace("utf8mb4_unicode_ci","utf8mb4_bin")
            (out/"matrixone-schema.sql").write_text(ddl)
            with pymysql.connect(host=db.host,port=db.port,user=db.username,password=db.password,database=db.database,autocommit=True) as con,con.cursor() as cursor:
                for stmt in sqlparse.split(ddl):cursor.execute(stmt)
        program=([root/"npm-vane/node_modules/.bin/tsx",kit/"case.ts"] if project=="langwatch" else
                 ["node","-r",str(root/"npm-enclave/node_modules/ts-node/register/transpile-only"),str(kit/"case.cjs")])
        for phase in ("warm","cold"):
            subprocess.run([*program,phase],env=env,cwd=kit,check=True,timeout=75)
        return json.loads(receipt.read_text())
