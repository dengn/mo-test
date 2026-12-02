import json,os,shutil,subprocess
from pathlib import Path
from sqlalchemy.engine import make_url

async def exercise(url,out,kind):
    """Chatbox image-generation history persists parent-child records, completed task and thumbnail metadata. Paging, update and targeted deletion are compared with SQLite after starting fresh Node processes."""
    root=Path(__file__).resolve().parents[1]
    kit=root/"npm-chatbox"
    for rel in ("src/renderer/storage/SQLiteImageGenerationStorage.ts","src/renderer/storage/image-history.node.ts","packages/chatbox-core/src/persistence/capacitor-compatible-schema.ts"):
        dest=kit/rel
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(root/"sources/chatbox"/rel,dest)
    modules=kit/"node_modules"
    if not modules.exists():modules.symlink_to((root/"npm-archon/node_modules").resolve(),target_is_directory=True)
    shutil.copyfile(root/"bench/chatbox-case.ts",kit/"case.ts")
    db=make_url(url)
    endpoint=(out/"image-history.sqlite").as_uri() if kind=="sqlite" else db.set(drivername="matrixone").render_as_string(hide_password=False)
    receipt=out/(kind+"-history.json")
    for phase in ("warm","cold"):
        subprocess.run([root/"npm-vane/node_modules/.bin/tsx",kit/"case.ts",phase],env=dict(os.environ,CHATBOX_TEST_URL=endpoint,CHATBOX_RECEIPT=str(receipt)),cwd=kit,check=True,timeout=90)
    return json.loads(receipt.read_text())
