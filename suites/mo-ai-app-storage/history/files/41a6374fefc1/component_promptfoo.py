import json,os,subprocess
from pathlib import Path
from sqlalchemy.engine import make_url
async def exercise(url,out,kind):
    """Promptfoo's evaluation TraceStore records a synthetic summarization trace, deduplicates spans and verifies parent-child linkage, model token counts and evaluation metadata after restarting the application client. Reference is libSQL/SQLite."""
    root=Path(__file__).resolve().parents[1];receipt=out/(kind+"-trace.json")
    env=dict(os.environ,PROMPTFOO_CONFIG_DIR=str(out),PROMPTFOO_DISABLE_TELEMETRY="1",PROMPTFOO_DISABLE_FILE_LOGGING="true")
    if kind=="matrixone":env["PROMPTFOO_TRACE_MATRIXONE_URL"]=make_url(url).set(drivername="mysql").render_as_string(hide_password=False)
    for phase in ("warm","cold"):
        subprocess.run([root/"npm-vane/node_modules/.bin/tsx",root/"bench/promptfoo-case.ts",phase,receipt],cwd=root,env=env,timeout=100,check=True)
    return json.loads(receipt.read_text())
