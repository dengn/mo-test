import json,os,subprocess
from pathlib import Path
from sqlalchemy.engine import make_url
async def exercise(url,out,kind):
    """OpenAgent's actual XORM store-favorite repository toggles stars and watches for two users, then fresh Go processes check the stored memberships on the original SQLite driver and on MatrixOne."""
    root=Path(__file__).resolve().parents[1];db=make_url(url);receipt=out/(kind+"-favorites.json")
    dsn=str(out/"favorites.sqlite") if kind=="sqlite" else f"{db.username}:{db.password}@tcp({db.host}:{db.port})/{db.database}?charset=utf8mb4&parseTime=true"
    env=dict(os.environ,OPENAGENT_CASE_DSN=dsn)
    for phase in ("warm","cold"):
        subprocess.run([root/"go-openagent/openagent-trial","sqlite3" if kind=="sqlite" else "mysql",phase,receipt],cwd=root,env=env,check=True,timeout=90)
    return json.loads(receipt.read_text())
