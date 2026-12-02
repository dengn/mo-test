import json
import os
from pathlib import Path
import subprocess
from sqlalchemy.engine import make_url

async def exercise(url,out,kind):
    """GEOFlow's Laravel AiConversationRepository creates, appends, renames and archives conversations. Fresh PHP processes check message roles, usage, metadata and admin visibility using Eloquent on SQLite and MatrixOne."""
    root=Path(__file__).resolve().parents[1]
    runtime=root.parent/"cache/geoflow-php"
    sqlite=out/"geoflow.sqlite"
    if kind=="sqlite":
        sqlite.touch()
    db=make_url(url)
    receipt=out/(kind+"-workspace.json")
    env=dict(os.environ,GEOFLOW_RECEIPT=str(receipt),DB_CONNECTION="sqlite" if kind=="sqlite" else "mysql",
             DB_HOST="127.0.0.1",DB_PORT="16001",DB_USERNAME="root",DB_PASSWORD="111",
             DB_DATABASE=str(sqlite) if kind=="sqlite" else db.database,DB_COLLATION="utf8mb4_bin",
             LD_LIBRARY_PATH=str(runtime/"root/usr/lib/x86_64-linux-gnu")+":"+str(runtime/"root/lib/x86_64-linux-gnu"))
    for phase in ("warm","cold"):
        subprocess.run([runtime/"root/usr/bin/php8.4","-c",runtime/"php.ini",root/"bench/geoflow-case.php",phase],cwd=root,env=env,timeout=90,check=True)
    return json.loads(receipt.read_text())
