import json,os,subprocess
from pathlib import Path
from sqlalchemy.engine import make_url
async def exercise(url,out,kind):
    """Vane Next.js chat API and search message storage. Create chats, complete/regenerate responses, re-open from a new process and delete through its route."""
    root=Path(__file__).resolve().parents[1];project=root/"sources/vane";kit=root/"npm-vane"
    uri=make_url(url)
    data=out/("vane-"+kind);data.mkdir()
    (data/"data").mkdir();(data/"drizzle").symlink_to(project/"drizzle",target_is_directory=True)
    receipt=out/(kind+"-vane.json")
    env=dict(os.environ,DATA_DIR=str(data),VANE_CASE_PROJECT=str(project),VANE_CASE_RECEIPT=str(receipt),NODE_PATH=str(kit/"node_modules"))
    exe=str(kit/"node_modules/.bin/tsx")
    if kind=="matrixone":env["VANE_MATRIXONE_URL"]=uri.set(drivername="mysql").render_as_string(hide_password=False)
    else:
        env.pop("VANE_MATRIXONE_URL",None)
        subprocess.run([exe,"src/lib/db/migrate.ts"],cwd=project,env=env,check=True,timeout=60)
    for action in ("warm","cold"):
        subprocess.run([exe,"--tsconfig",str(project/"tsconfig.json"),str(root/"bench/vane-case.ts"),action],cwd=project,env=env,check=True,timeout=80)
    return json.loads(receipt.read_text())
