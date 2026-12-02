import json
import os
import subprocess
from pathlib import Path

import pymysql
from sqlalchemy.engine import make_url

async def exercise(url,out,kind):
    """OpenLIT realtime rule engine over its Prisma application schema. Load enabled rules, edit thresholds, disable one rule, invalidate the cache and read in a fresh process."""
    import sqlparse
    root=Path(__file__).resolve().parents[1]
    kit=root/"npm-openlit"/kind
    db=make_url(url)
    cli=root/"npm-prisma5/node_modules/.bin/prisma"
    tsx=root/"npm-vane/node_modules/.bin/tsx"
    receipt=out/(kind+"-engine.json")
    dsn="file:"+db.database if kind=="sqlite" else db.set(drivername="mysql").render_as_string(hide_password=False)
    env=dict(os.environ,DATABASE_URL=dsn,SQLITE_DATABASE_URL=dsn,OPENLIT_MATRIXONE_URL=dsn,OPENLIT_RECEIPT=str(receipt),RAYON_NUM_THREADS="2",TOKIO_WORKER_THREADS="2",PRISMA_HIDE_UPDATE_MESSAGE="1")
    schema=kit/"schema/schema.prisma"
    if kind=="sqlite":
        Path(db.database).touch(exist_ok=True)
        subprocess.run([cli,"db","push","--schema",schema,"--skip-generate"],cwd=kit,env=env,check=True,timeout=90)
    else:
        ddl=subprocess.check_output([cli,"migrate","diff","--from-empty","--to-schema-datamodel",schema,"--script"],cwd=kit,env=env,text=True,timeout=90)
        ddl=ddl.replace("utf8mb4_unicode_ci","utf8mb4_bin")
        (out/"matrixone-schema.sql").write_text(ddl)
        with pymysql.connect(host=db.host,port=db.port,user=db.username,password=db.password,database=db.database,autocommit=True) as con,con.cursor() as cur:
            for statement in sqlparse.split(ddl):
                cur.execute(statement)
    for phase in ("warm","cold"):
        subprocess.run([tsx,"--tsconfig",kit/"tsconfig.json",kit/"case.ts",phase],cwd=kit,env=env,check=True,timeout=80)
    return json.loads(receipt.read_text())
