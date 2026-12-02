import json
import os
import subprocess
from pathlib import Path
from sqlalchemy.engine import make_url

async def exercise(url,out,kind):
    """Archon's workflow-node session repository retains the latest provider session per workflow, node and conversation scope and deletes only the requested node. SQLite and MatrixOne are reopened in new processes."""
    root=Path(__file__).resolve().parents[1]
    kit=root/"npm-archon"
    src=root/"sources/archon"
    deps=kit/"node_modules"
    aliases=deps/"@archon"
    aliases.mkdir(exist_ok=True)
    for package in (src/"packages").iterdir():
        if (package/"package.json").is_file():
            alias=aliases/package.name
            if not alias.exists():alias.symlink_to(package.resolve(),target_is_directory=True)
    dest=src/"node_modules"
    if not dest.exists():dest.symlink_to(deps.resolve(),target_is_directory=True)
    receipt=out/(kind+"-sessions.json")
    env=dict(os.environ,ARCHON_HOME=str(out/("archon-"+kind)),ARCHON_TEST_RECEIPT=str(receipt),ARCHON_TELEMETRY_DISABLED="true",DO_NOT_TRACK="1")
    env.pop("DATABASE_URL",None)
    if kind=="matrixone":env["ARCHON_NODE_SESSIONS_MATRIXONE_URL"]=make_url(url).set(drivername="mysql").render_as_string(hide_password=False)
    for op in ("warm","cold"):
        subprocess.run([root/"npm-claudemem/node_modules/.bin/bun",kit/"case.ts",op],check=True,cwd=src,env=env,timeout=100)
    return json.loads(receipt.read_text())
