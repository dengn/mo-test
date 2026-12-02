import json,os,shutil,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[1]
source=root/"sources/openlit/src/client"
kit=root/"npm-openlit"
cli=root/"npm-prisma5/node_modules/.bin/prisma"
for backend in ("sqlite","matrixone"):
    dest=kit/backend
    (dest/"schema").mkdir(parents=True,exist_ok=True)
    pkg=dest/"node_modules/@prisma/client"
    if not pkg.exists():
        shutil.copytree(root/"npm-prisma5/node_modules/@prisma/client",pkg)
    schema=dest/"schema/schema.prisma"
    if backend=="sqlite":
        shutil.copyfile(source/"prisma/schema.prisma",schema)
    else:
        subprocess.run(["node",source/"prisma/matrixone-schema.mjs",schema],check=True)
    s=schema.read_text()
    s='\n'.join(line for line in s.splitlines() if 'binaryTargets' not in line)
    s=s.replace('provider      = "prisma-client-js"','provider = "prisma-client-js"\n  output = "../node_modules/.prisma/client"')
    schema.write_text(s+'\n')
    for path in ["src/lib/prisma.ts","src/lib/platform/realtime/rule-source.ts","src/lib/platform/realtime/types.ts"]:
        target=dest/path
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(source/path,target)
    shutil.copyfile(root/"bench/openlit-case.ts",dest/"case.ts")
    (dest/"tsconfig.json").write_text(json.dumps({"compilerOptions":{"target":"ES2022","baseUrl":".","paths":{"@/*":["./src/*"]}}}))
    env=dict(os.environ,DATABASE_URL="file:/tmp/openlit-generation.sqlite" if backend=="sqlite" else "mysql://localhost:16001/openlit_generation",PRISMA_GENERATE_SKIP_AUTOINSTALL="1",PRISMA_HIDE_UPDATE_MESSAGE="1",RAYON_NUM_THREADS="2")
    env.update(SQLITE_DATABASE_URL=env["DATABASE_URL"],OPENLIT_MATRIXONE_URL=env["DATABASE_URL"])
    subprocess.run([cli,"generate","--schema",schema],env=env,cwd=dest,check=True)
    assert (dest/"node_modules/.prisma/client/index.js").is_file(),dest
