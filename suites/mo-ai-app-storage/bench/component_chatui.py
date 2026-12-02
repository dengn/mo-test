import contextlib,json,os,shutil,subprocess
from pathlib import Path
from sqlalchemy.engine import make_url
from mongo_reference import reference

REFERENCE_BACKEND="mongodb"
async def exercise(url,out,kind):
    """Hugging Face Chat UI's settings persistence path used by its SvelteKit routes preserves scoped model choice, timestamp types, prompt map replacement and field projection after two separate application processes on real MongoDB and MatrixOne."""
    root=Path(__file__).resolve().parents[1]
    kit=root/"npm-chatui"
    kit.mkdir(exist_ok=True)
    deps=kit/"node_modules"
    if not deps.exists():deps.symlink_to((root/"npm-mongo-ref/node_modules").resolve(),target_is_directory=True)
    shutil.copyfile(root/"sources/chatui/src/lib/server/userSettingsStore.ts",kit/"userSettingsStore.ts")
    shutil.copyfile(root/"bench/chatui-case.ts",kit/"case.ts")
    receipt=out/(kind+"-settings.json")
    with contextlib.ExitStack() as stack:
        env=dict(os.environ,CHATUI_RECEIPT=str(receipt))
        if kind=="mongodb":env["LOCAL_MONGODB_URL"]=stack.enter_context(reference(out))
        else:env["CHATUI_MATRIXONE_SETTINGS_URL"]=make_url(url).set(drivername="mysql").render_as_string(hide_password=False)
        for phase in ("warm","cold"):
            subprocess.run([root/"npm-vane/node_modules/.bin/tsx",kit/"case.ts",phase],env=env,cwd=kit,check=True,timeout=80)
    return json.loads(receipt.read_text())
