import json,os,subprocess,shutil
from pathlib import Path
from sqlalchemy.engine import make_url
async def exercise(url,out,kind):
    """OpenClaw Team Reports' run journal starts and settles report jobs, rejects a second settlement, prunes old completed jobs, and reopens to verify filtered history with parsed period and summary metadata against SQLite."""
    root=Path(__file__).resolve().parents[1];kit=root/"npm-openclaw";src=root/"sources/openclaw/extensions/team-reports/src"
    (kit/"src").mkdir(exist_ok=True)
    for f in ("run-journal.ts","store-schema.ts","store-contract.ts","periods.ts"):
        shutil.copyfile(src/f,kit/"src"/f)
    shutil.copyfile(root/"bench/openclaw-case.ts",kit/"case.ts")
    env=dict(os.environ,NODE_PATH=os.pathsep.join(str(root/d/"node_modules") for d in ("npm-lmnr","npm-ogam")))
    if kind=="matrixone":env["OPENCLAW_TEAM_REPORT_RUNS_MATRIXONE_URL"]=make_url(url).set(drivername="matrixone").render_as_string(hide_password=False)
    receipt=out/(kind+"-runs.json")
    for phase in ("warm","cold"):
        subprocess.run([root/"npm-vane/node_modules/.bin/tsx",kit/"case.ts",phase,out/(kind+".sqlite"),receipt],cwd=kit,env=env,timeout=90,check=True)
    return json.loads(receipt.read_text())
