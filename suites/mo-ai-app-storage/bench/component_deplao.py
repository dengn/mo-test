import json, os, subprocess
from pathlib import Path
from sqlalchemy.engine import make_url

async def exercise(url,out,kind):
    """Deplao's PluginLogStore batches AI-workflow plugin logs, retains the newest 5,000 per plugin and clears one plugin. Fresh processes compare ordering and isolation with SQLite."""
    root=Path(__file__).resolve().parents[1]
    env=dict(os.environ,NODE_PATH=str(root/"npm-ogam/node_modules"))
    if kind=="matrixone":
        env["DEPLAO_PLUGIN_LOG_MATRIXONE_URL"]=make_url(url).set(drivername="matrixone").render_as_string(hide_password=False)
    receipt=out/(kind+"-plugin-logs.json")
    for phase in ("warm","cold"):
        subprocess.run([root/"npm-vane/node_modules/.bin/tsx",root/"bench/deplao-case.ts",phase,out/"original.sqlite",receipt],env=env,check=True,timeout=100)
    return json.loads(receipt.read_text())
