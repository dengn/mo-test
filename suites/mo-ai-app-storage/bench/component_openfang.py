import json,os,subprocess
from pathlib import Path
from sqlalchemy.engine import make_url

async def exercise(url,out,kind):
    """OpenFang's actual Rust MemorySubstrate sets, replaces, deletes, lists and reads structured per-agent JSON. Independent processes compare the built-in SQLite path to MatrixOne and verify one agent's writes do not change another agent."""
    root=Path(__file__).resolve().parents[1]
    program=root/"rust-openfang/bin/matrixone-openfang-trial"
    db=out/(kind+"-agents.sqlite")
    receipt=out/(kind+"-memory.json")
    env=dict(os.environ)
    if kind=="matrixone":env["OPENFANG_MATRIXONE_KV_URL"]=make_url(url).set(drivername="mysql").render_as_string(hide_password=False)
    for phase in ("warm","cold"):
        subprocess.run([program,phase,db,receipt],cwd=root,env=env,check=True,timeout=90)
    return json.loads(receipt.read_text())
