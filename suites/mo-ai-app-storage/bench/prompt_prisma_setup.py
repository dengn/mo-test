"""Generate stock PostgreSQL and MatrixOne clients from each application's pinned Prisma model."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
prisma=root/"npm-prisma5/node_modules/.bin/prisma"
for project in sys.argv[1:]:
    src=root/"sources"/project
    schema_src=src/("apps/server/prisma" if project=="pezzo" else "prisma")
    for dialect in ("postgres","matrixone"):
        kit=root/("npm-"+project)/dialect
        kit.mkdir(parents=True,exist_ok=True)
        target=kit/"schema.prisma"
        if dialect=="matrixone":
            subprocess.run(["node",schema_src/"matrixone-schema.mjs",target],check=True)
        else:
            shutil.copyfile(schema_src/"schema.prisma",target)
        s=target.read_text()
        # Only the application Prisma client is required by these service flows.
        s=re.sub(r'generator nestgraphql \{.*?\n\}', '', s, flags=re.S)
        s=re.sub(r'generator client \{.*?\n\}', 'generator client {\n  provider = "prisma-client-js"\n  output = "./node_modules/.prisma/client"\n}',s,flags=re.S)
        target.write_text(s)
        modules=kit/"node_modules"
        client=modules/"@prisma/client"
        if not client.exists():shutil.copytree(root/"npm-prisma5/node_modules/@prisma/client",client)
        if project=="pezzo":
            for dep in ("@nestjs","rxjs","reflect-metadata"):
                link=modules/dep
                if not link.exists():link.symlink_to(root/"npm-enclave/node_modules"/dep,target_is_directory=True)
            for relative in ("prisma.service.ts","prompt-environments/prompt-environments.service.ts"):
                dest=kit/relative;dest.parent.mkdir(exist_ok=True)
                shutil.copyfile(src/"apps/server/src/app"/relative,dest)
        else:
            shutil.copyfile(src/"lib/promptset-stats.ts",kit/"promptset-stats.ts")
        shutil.copyfile(root/"bench"/(project+"-case.cjs"),kit/"case.cjs")
        loc="postgresql://postgres@localhost/placeholder" if dialect=="postgres" else "mysql://root@localhost/placeholder"
        env=dict(os.environ,DATABASE_URL=loc,POSTGRES_PRISMA_URL=loc,POSTGRES_URL_NON_POOLING=loc,PEZZO_MATRIXONE_URL=loc,LANGTRACE_MATRIXONE_URL=loc,PRISMA_GENERATE_SKIP_AUTOINSTALL="1",PRISMA_HIDE_UPDATE_MESSAGE="1",RAYON_NUM_THREADS="2")
        subprocess.run([prisma,"generate","--schema",target],cwd=kit,env=env,check=True,timeout=120)
        assert (modules/".prisma/client/index.js").is_file(), str(kit)
