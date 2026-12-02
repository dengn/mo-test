import os,shutil,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[1]
src=root/"sources/langwatch"
base=root/"npm-langwatch"
mods=base/"node_modules"
for package in ("time","observability","ksuid"):
    folder=mods/"@langwatch"/package
    if not folder.exists():
        shutil.copytree(src/"packages"/package,folder,ignore=shutil.ignore_patterns("node_modules","dist",".git"))
for kind,dialect in (("postgres","postgresql"),("matrixone","mysql")):
    kit=base/kind
    kit.mkdir(exist_ok=True)
    dest=kit/"node_modules/@prisma/client"
    if not dest.exists():shutil.copytree(root/"npm-prisma5/node_modules/@prisma/client",dest)
    schema=kit/"schema.prisma"
    subprocess.run(["node",src/"packages/prisma-client/prisma/prompt-tags-schema.mjs",dialect,schema],check=True)
    repo=kit/"repo/prisma"
    repo.mkdir(parents=True,exist_ok=True)
    source=src/"modules/prompt/process/src/repositories"
    shutil.copyfile(source/"prisma/prisma.prompt-tag.repository.ts",repo/"prisma.prompt-tag.repository.ts")
    shutil.copyfile(source/"prompt-tag.repository.ts",repo.parent/"prompt-tag.repository.ts")
    shutil.copyfile(root/"bench/langwatch-case.ts",kit/"case.ts")
    env=dict(os.environ,DATABASE_URL=dialect+"://dummy@localhost/unused",PRISMA_GENERATE_SKIP_AUTOINSTALL="1",PRISMA_HIDE_UPDATE_MESSAGE="1")
    subprocess.run([root/"npm-prisma5/node_modules/.bin/prisma","generate","--schema",schema],cwd=kit,env=env,check=True)
    assert (kit/"node_modules/.prisma/client/index.js").is_file()
