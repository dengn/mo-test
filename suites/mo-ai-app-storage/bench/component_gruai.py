import json
import os
import subprocess
from pathlib import Path
from sqlalchemy.engine import make_url

async def exercise(url,out,kind):
    """gru-ai agent hook ingestion, default messages, event replacement and sorted dashboard bootstrap through a fresh process, compared with better-sqlite3."""
    root=Path(__file__).resolve().parents[1]
    db=make_url(url)
    kit=root/"npm-gruai"
    receipt=out/(kind+"-events.json")
    env=dict(os.environ,GRUAI_EVENT_SQLITE_PATH=db.database,GRUAI_RECEIPT=str(receipt))
    if kind=="matrixone":env["GRUAI_MATRIXONE_URL"]=db.set(drivername="mysql").render_as_string(hide_password=False)
    else:env.pop("GRUAI_MATRIXONE_URL",None)
    for action in ("warm","cold"):
        subprocess.run([root/"npm-vane/node_modules/.bin/tsx",kit/"case.ts",action],env=env,cwd=kit,check=True,timeout=70)
    return json.loads(receipt.read_text())
