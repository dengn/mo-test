import contextlib,json,os,shutil,subprocess
from pathlib import Path
from sqlalchemy.engine import make_url
from mongo_reference import reference
REFERENCE_BACKEND="mongodb"

async def exercise(url,out,kind):
    """LibreChat's favorite-tool methods enforce user and tenant visibility, idempotent add and targeted removal. A fresh process verifies the same lists against real Mongoose/MongoDB and MatrixOne."""
    root=Path(__file__).resolve().parents[1]
    kit=root/"npm-librechat";kit.mkdir(exist_ok=True)
    src=root/"sources/librechat/packages/data-schemas/src"
    shutil.copytree(src,kit/"src",dirs_exist_ok=True)
    deps=kit/"node_modules"
    if not deps.exists():deps.symlink_to((root/"npm-mongo-ref/node_modules").resolve(),target_is_directory=True)
    (kit/"tsconfig.json").write_text(json.dumps({"compilerOptions":{"baseUrl":".","paths":{"~/*":["./src/*"]},"esModuleInterop":True}}))
    shutil.copyfile(root/"bench/librechat-case.ts",kit/"case.ts")
    receipt=out/(kind+"-favorites.json")
    with contextlib.ExitStack() as stack:
        env=dict(os.environ,LIBRECHAT_RECEIPT=str(receipt),TENANT_ISOLATION_STRICT="true",NODE_ENV="test",LOG_DIR=str(out/"mongo-logs"))
        if kind=="mongodb":env["LOCAL_MONGODB_URL"]=stack.enter_context(reference(out))
        else:env["LIBRECHAT_MATRIXONE_FAVORITES_URL"]=make_url(url).set(drivername="mysql").render_as_string(hide_password=False)
        for phase in ("warm","cold"):
            subprocess.run([root/"npm-vane/node_modules/.bin/tsx","--tsconfig",kit/"tsconfig.json",kit/"case.ts",phase],cwd=kit,env=env,check=True,timeout=100)
    return json.loads(receipt.read_text())
