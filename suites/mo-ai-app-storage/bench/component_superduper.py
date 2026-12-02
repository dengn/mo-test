import os,sys,subprocess,json
from pathlib import Path
from sqlalchemy.engine import make_url
async def exercise(url,out,kind):
    """SuperDuper's SQL data layer applies a prediction table, inserts result records and updates and deletes individual results. A new process executes a SuperDuper projection query and compares its decoded predictions with SQLite."""
    root=Path(__file__).resolve().parents[1]
    receipt=out/(kind+"-predictions.json")
    folder=out/("superduper-"+kind);folder.mkdir()
    dsn="sqlite:///"+str(folder/"predictions.sqlite") if kind=="sqlite" else make_url(url).set(drivername="matrixone").render_as_string(hide_password=False)
    env=dict(os.environ,SUPERDUPER_CASE_URL=dsn,SUPERDUPER_RECEIPT=str(receipt),SUPERDUPER_ARTIFACT_STORE=str(folder/"artifacts"),SUPERDUPER_DISABLE_TELEMETRY="1",LD_LIBRARY_PATH=str(root.parent/"cache/superduper-mysql/root/usr/lib/x86_64-linux-gnu"))
    for phase in ("warm","cold"):
        subprocess.run([sys.executable,root/"bench/superduper_case.py",phase],cwd=folder,env=env,check=True,timeout=180)
    return json.loads(receipt.read_text())
