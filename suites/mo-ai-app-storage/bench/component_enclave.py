import json,os,subprocess
from pathlib import Path
from sqlalchemy.engine import make_url
async def exercise(url,out,kind):
    """Enclave shared-world SystemConfigService stores independent tenant notes and the world AI model selection, then reads both tenants from a separate process."""
    root=Path(__file__).resolve().parents[1]
    kit=root/"npm-enclave"
    receipt=out/(kind+"-enclave.json")
    url=make_url(url)
    env=dict(os.environ,NODE_PATH=str(kit/"node_modules"),MAIN_MODE="shared-world",
             TS_NODE_SKIP_PROJECT="true",TS_NODE_COMPILER_OPTIONS=json.dumps({"module":"commonjs","moduleResolution":"node","target":"es2022","experimentalDecorators":True,"emitDecoratorMetadata":True,"esModuleInterop":True}),
             ENCLAVE_CASE_SOURCE=str(root/"sources/enclave/api/src/modules"),ENCLAVE_CASE_SQLITE=url.database,ENCLAVE_RECEIPT=str(receipt))
    if kind=="matrixone":env["ENCLAVE_MATRIXONE_CONFIG_URL"]=url.set(drivername="mysql").render_as_string(hide_password=False)
    else:env.pop("ENCLAVE_MATRIXONE_CONFIG_URL",None)
    for action in ("warm","cold"):
        subprocess.run(["node","-r",str(kit/"node_modules/ts-node/register/transpile-only"),str(root/"bench/enclave-case.cjs"),action],env=env,cwd=kit,check=True,timeout=60)
    return json.loads(receipt.read_text())
