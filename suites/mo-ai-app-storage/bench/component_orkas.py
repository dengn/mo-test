import os,json,shutil,subprocess
from pathlib import Path
from sqlalchemy.engine import make_url
async def exercise(url,out,kind):
    """Orkas's production openVecStore indexes 512-dimensional library chunks, replaces embeddings transactionally, searches by L2 distance and removes files. Cold readers compare two isolated libraries, rankings, distances and chunk text with sqlite-vec."""
    root=Path(__file__).resolve().parents[1];kit=root/"npm-orkas";src=root/"sources/orkas/src/main/features"
    for n in ("vec_store.ts","matrixone_vec_store.ts"):shutil.copyfile(src/n,kit/n)
    shutil.copyfile(root/"bench/orkas-case.ts",kit/"case.ts")
    env=dict(os.environ,NODE_PATH=str(root/"npm-agentsbuilder/node_modules"));receipt=out/(kind+"-ranking.json")
    if kind=="matrixone":env["ORKAS_VECTOR_MATRIXONE_URL"]=make_url(url).set(drivername="mysql").render_as_string(hide_password=False)
    for phase in ("warm","cold"):
        subprocess.run([root/"npm-vane/node_modules/.bin/tsx",kit/"case.ts",phase,out/(kind+"-library"),receipt],env=env,cwd=kit,timeout=120,check=True)
    return json.loads(receipt.read_text())
