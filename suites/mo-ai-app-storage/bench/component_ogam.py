import json,os,subprocess,shutil
from pathlib import Path
from sqlalchemy.engine import make_url

async def exercise(url,out,kind):
    """OGAM's actual RAG knowledge-document membership repository adds, reidentifies, disables and removes documents. Node-side SQLite and native MatrixOne preserve per-project membership after independent process restarts."""
    root=Path(__file__).resolve().parents[1]
    kit=root/"npm-ogam"
    src=root/"sources/ogam"
    for file in ("src/services/rag/database.ts","src/services/rag/database.node.ts","src/utils/logger.ts","src/utils/generateId.ts"):
        target=kit/file
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src/file,target)
    shutil.copyfile(root/"bench/ogam-case.ts",kit/"case.ts")
    db=make_url(url)
    target=(out/"rag.sqlite").as_uri() if kind=="sqlite" else db.set(drivername="matrixone").render_as_string(hide_password=False)
    receipt=out/(kind+"-membership.json")
    for phase in ("warm","cold"):
        subprocess.run([root/"npm-vane/node_modules/.bin/tsx",kit/"case.ts",phase],cwd=kit,env=dict(os.environ,OGAM_TEST_URL=target,OGAM_RECEIPT=str(receipt)),check=True,timeout=100)
    return json.loads(receipt.read_text())
