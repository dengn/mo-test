import json
import os
import subprocess
import sys
from pathlib import Path
from sqlalchemy.engine import make_url

async def exercise(url, out, kind):
    """BiSheng chat project repository creates idempotently, renames and soft deletes projects. A fresh process verifies the name, deletion and tenant isolation."""
    root = Path(__file__).resolve().parents[1]
    uri = make_url(url).set(drivername="sqlite" if kind == "sqlite" else "matrixone+pymysql")
    receipt = out / (kind + "-project.json")
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(root/"sources/bisheng/src/backend"),str(root.parent/"matrixone-sqlalchemy")]), BISHENG_CASE_URL=uri.render_as_string(hide_password=False), BISHENG_RECEIPT=str(receipt))
    for phase in ("warm", "cold"):
        with (out / (kind+"-bisheng-"+phase+".log")).open("w") as log:
            subprocess.run([sys.executable,str(root/"bench/bisheng_case.py"),phase],env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=100)
    return json.loads(receipt.read_text())
