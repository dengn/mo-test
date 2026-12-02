import json,os,subprocess
from pathlib import Path
from sqlalchemy.engine import make_url
REFERENCE_BACKEND="postgresql-pglite"
async def exercise(url,out,kind):
    """Claude-Mem server's API-key rate-limiting middleware. Compare independent per-key request budgets, HTTP 429 responses and persisted counters across process restart."""
    root=Path(__file__).resolve().parents[1]
    repo=root/"sources/claudemem"
    kit=root/"npm-claudemem"
    receipt=out/(kind+"-limiter.json")
    env=dict(os.environ,CLAUDE_CASE_SOURCE=str(repo),CLAUDE_CASE_PG=str(out/"pglite"),CLAUDE_CASE_RECEIPT=str(receipt),NODE_PATH=str(kit/"node_modules"),BUN_CONFIG_NO_INSTALL="1")
    if kind=="matrixone":env["CLAUDE_MEM_MATRIXONE_RATE_LIMIT_URL"]=make_url(url).set(drivername="mysql").render_as_string(hide_password=False)
    else:env.pop("CLAUDE_MEM_MATRIXONE_RATE_LIMIT_URL",None)
    for phase in ("warm","cold"):
        subprocess.run([kit/"node_modules/.bin/bun",root/"bench/claudemem-case.ts",phase],cwd=repo,env=env,check=True,timeout=60)
    return json.loads(receipt.read_text())
