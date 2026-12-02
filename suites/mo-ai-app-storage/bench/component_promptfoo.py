import json
import os
from pathlib import Path
import subprocess

import pymysql
from sqlalchemy.engine import make_url

async def exercise(url,out,kind):
    """Promptfoo's TraceStore persists evaluation-linked spans, rejects absent evaluations, preserves duplicate span identity and purges expired traces. Independent application processes verify both retained and deleted data against SQLite/libSQL."""
    root=Path(__file__).resolve().parents[1]
    receipt=out/(kind+"-trace.json")
    config=out/(kind+"-config")
    config.mkdir()
    env=dict(os.environ,PROMPTFOO_CONFIG_DIR=str(config),PROMPTFOO_DISABLE_TELEMETRY="1",PROMPTFOO_DISABLE_FILE_LOGGING="true")
    env.pop("PROMPTFOO_TRACE_MATRIXONE_URL",None)
    env.pop("PROMPTFOO_TRACE_EVALUATION_BACKEND",None)
    if kind=="matrixone":
        db=make_url(url)
        env.update(PROMPTFOO_TRACE_MATRIXONE_URL=db.set(drivername="mysql").render_as_string(hide_password=False),
                   PROMPTFOO_TRACE_EVALUATION_BACKEND="matrixone")
        with pymysql.connect(host=db.host,port=db.port,user=db.username,password=db.password,database=db.database,autocommit=True) as conn,conn.cursor() as cur:
            cur.execute("CREATE TABLE evals(id VARCHAR(512) PRIMARY KEY)")
            cur.execute("INSERT INTO evals(id) VALUES ('eval-local')")
    for phase in ("warm","cold"):
        subprocess.run([root/"npm-vane/node_modules/.bin/tsx",root/"bench/promptfoo-case.ts",phase,receipt],cwd=root,env=env,timeout=100,check=True)
    if kind=="matrixone":assert not (config/"promptfoo.db").exists()
    return json.loads(receipt.read_text())
