"""Generate both pinned Prisma clients for AnythingLLM, preserving non-indexed content as LONGTEXT."""
from pathlib import Path
import os,re,subprocess
root=Path(__file__).resolve().parents[1]
project=root/"sources/anythingllm/server"
kit=root/"npm-prisma5"
cli=kit/"node_modules/.bin/prisma"
raw=(project/"prisma/schema.prisma").read_text()
env=dict(os.environ,PRISMA_HIDE_UPDATE_MESSAGE="true",PRISMA_SKIP_POSTINSTALL_GENERATE="true")
for kind in ("sqlite","matrixone"):
    text=raw.replace('url      = "file:../storage/anythingllm.db"','url      = env("DATABASE_URL")')
    if kind=="matrixone":
        text=text.replace('provider = "sqlite"','provider = "mysql"')
        text=text.replace('provider = "prisma-client-js"','provider = "prisma-client-js"\n  output = "'+str(project/"generated/matrixone-client")+'"')
        def add_types(block):
            groups=block.group()
            indexed=set()
            for m in re.finditer(r'@@(?:id|index|unique)\(\[([^\]]*)\]',groups):
                indexed.update(x.strip().split('(')[0] for x in m[1].split(','))
            def typed(line):
                m=re.match(r'(\s*)(\w+)\s+String\??(?:\s|$)',line)
                if not m or m[2] in indexed or any(x in line for x in ('@id','@unique','@db.','@default(')):return line
                before,sep,comment=line.partition('//')
                return before.rstrip()+' @db.LongText'+(' //'+comment if sep else '')
            return '\n'.join(typed(line) for line in groups.splitlines())
        text=re.sub(r'(?ms)^model \w+ \{.*?^\}',add_types,text)
    schema=kit/(kind+".prisma");schema.write_text(text)
    env["DATABASE_URL"]="mysql://root:111@127.0.0.1:16001/unopened" if kind=="matrixone" else "file:unused.db"
    subprocess.run([str(cli),"generate","--schema",str(schema)],cwd=kit,env=env,check=True)
