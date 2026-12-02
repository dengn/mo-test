import json,os,subprocess
from pathlib import Path
from sqlalchemy.engine import make_url
root=Path(__file__).resolve().parents[1]
async def exercise(url,out,kind):
    """AnythingLLM memory model creates workspace memories, updates and promotes one, then deletes it after a process restart."""
    db=make_url(url)
    if kind=="sqlite":Path(db.database).touch(exist_ok=True)
    dsn=("file:"+db.database if kind=="sqlite" else db.set(drivername="mysql").render_as_string(hide_password=False))
    kit=root/"npm-prisma5";project=root/"sources/anythingllm/server"
    receipt=out/(kind+"-app.json")
    env=dict(os.environ,DATABASE_URL=dsn,DATABASE_PROVIDER=kind,ANYTHING_PROJECT=str(project),
             NODE_PATH=str(kit/"node_modules"),CASE_OUT=str(receipt),RAYON_NUM_THREADS="2",TOKIO_WORKER_THREADS="2")
    with (out/(kind+"-migration.log")).open('w') as log:
        cli=str(kit/"node_modules/.bin/prisma")
        if kind=="sqlite":
            subprocess.run([cli,"db","push","--skip-generate","--schema",str(kit/(kind+".prisma"))],cwd=kit,env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=100)
        else:
            import pymysql, sqlparse
            source=subprocess.check_output([cli,"migrate","diff","--from-empty","--to-schema-datamodel",str(kit/"matrixone.prisma"),"--script"],cwd=kit,env=env,text=True,timeout=100)
            # SQLite uses binary text equality by default. Preserve it on unique keys and ordinary comparisons.
            ddl=source.replace("utf8mb4_unicode_ci","utf8mb4_bin")
            (out/"matrixone-schema.sql").write_text(ddl)
            with pymysql.connect(host=db.host,port=db.port,user=db.username,password=db.password,database=db.database,autocommit=True) as conn,conn.cursor() as cur:
                for statement in sqlparse.split(ddl):
                    print(statement[:150],file=log,flush=True)
                    cur.execute(statement)
    for action in ("warm","cold"):
        subprocess.run(["node",str(root/"bench/anything_case.cjs"),action],env=env,cwd=project,check=True,timeout=90)
    return json.loads(receipt.read_text())
