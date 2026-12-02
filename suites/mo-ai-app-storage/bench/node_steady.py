"""Persistent Node application clients with a new process for recovery checks."""
import asyncio
import json
import os
import shutil
from pathlib import Path

PROJECTS = {"agentsbuilder", "archon", "chatbox", "langwatch", "librechat", "ogam", "lmnr", "helicone", "chatui", "deplao", "promptfoo", "orkas", "openclaw", "vane", "claudemem", "gruai", "openlit", "langtrace", "pezzo", "anythingllm", "enclave"}

class Client:
    def __init__(self, proc, log):
        self.proc = proc
        self.log = log
        self.seq = 0
        self.pending = {}
        self.reader = asyncio.create_task(self.read())

    async def read(self):
        stdout=self.proc.stdout
        continuing_log=False
        try:
            while True:
                try:
                    line=await stdout.readuntil(b"\n")
                except asyncio.LimitOverrunError as exc:
                    self.log.write(await stdout.readexactly(exc.consumed))
                    continuing_log=True
                    continue
                except asyncio.IncompleteReadError as exc:
                    if exc.partial:self.log.write(exc.partial)
                    break
                if continuing_log or not line.startswith(b"MO_BENCH "):
                    self.log.write(line)
                    continuing_log=False
                    continue
                seq, ok, *failure = json.loads(line[9:])
                fut = self.pending.pop(seq, None)
                if fut is not None and not fut.done():
                    if ok:
                        fut.set_result(None)
                    else:
                        fut.set_exception(RuntimeError(failure[0]))
        finally:
            for fut in self.pending.values():
                if not fut.done():
                    fut.set_exception(RuntimeError("Node worker closed before acknowledging the request"))
            self.pending.clear()

    async def request(self, method, record):
        if self.reader.done():
            raise RuntimeError("Node application worker stopped")
        self.seq += 1
        seq = self.seq
        future = asyncio.get_running_loop().create_future()
        self.pending[seq] = future
        try:
            self.proc.stdin.write((json.dumps([seq, method, record])+"\n").encode())
            await self.proc.stdin.drain()
            await future
        finally:
            self.pending.pop(seq,None)

    async def close(self):
        self.proc.stdin.close()
        try:
            await asyncio.wait_for(self.proc.wait(), 30)
        except asyncio.TimeoutError:
            self.proc.kill()
            await self.proc.wait()
            raise
        finally:
            await self.reader
            self.log.close()
        if self.proc.returncode:
            raise RuntimeError(f"Node application exited {self.proc.returncode}")

async def build(project, name, out):
    root = Path(__file__).resolve().parents[1]
    kit = root/("npm-"+project)
    dsn = "mysql://root:111@127.0.0.1:16001/"+name
    env = dict(os.environ, ARCHON_NODE_SESSIONS_MATRIXONE_URL=dsn, ARCHON_HOME=str(out/"archon-home"),
        ARCHON_TELEMETRY_DISABLED="true", DO_NOT_TRACK="1", DATABASE_URL=dsn, RAYON_NUM_THREADS="2",
        TOKIO_WORKER_THREADS="2", VECTOR_STORE_ENGINE="matrixone", VECTOR_STORE_MATRIXONE_URL=dsn,
        OAB_CASE_DIR=str(out/"vector-files"), STEADY_MATRIX_URL=dsn.replace("mysql:", "matrixone:",1),
        LIBRECHAT_MATRIXONE_FAVORITES_URL=dsn, TENANT_ISOLATION_STRICT="true", NODE_ENV="test",LOG_DIR=str(out/"app-logs"))
    kit.mkdir(exist_ok=True)
    if project=="chatbox":
        for rel in ("src/renderer/storage/SQLiteImageGenerationStorage.ts","src/renderer/storage/image-history.node.ts","packages/chatbox-core/src/persistence/capacitor-compatible-schema.ts"):
            assert (kit/rel).read_bytes()==(root/"sources/chatbox"/rel).read_bytes(),rel
        package=json.loads((kit/"node_modules/mysql2/package.json").read_text())
        (out/"driver-version.json").write_text(json.dumps({"name":"mysql2","version":package["version"]}))
    env.update(APP_SOURCE=str(root/"sources"/project),GRUAI_MATRIXONE_URL=dsn,ENCLAVE_MATRIXONE_CONFIG_URL=dsn,MAIN_MODE="shared-world",
        VANE_MATRIXONE_URL=dsn,DATA_DIR=str(out),CLAUDE_MEM_MATRIXONE_RATE_LIMIT_URL=dsn,BUN_CONFIG_NO_INSTALL="1",
        PEZZO_MATRIXONE_URL=dsn,LANGTRACE_MATRIXONE_URL=dsn,OPENLIT_MATRIXONE_URL=dsn,SQLITE_DATABASE_URL=dsn,
        POSTGRES_PRISMA_URL=dsn,POSTGRES_URL_NON_POOLING=dsn,DATABASE_PROVIDER="matrixone")
    env.update(LMNR_COST_MATRIXONE_URL=dsn, HELICONE_MATRIXONE_ALERTS_URL=dsn,
        CHATUI_MATRIXONE_SETTINGS_URL=dsn, DEPLAO_PLUGIN_LOG_MATRIXONE_URL=env["STEADY_MATRIX_URL"],
        PROMPTFOO_CONFIG_DIR=str(out), PROMPTFOO_DISABLE_TELEMETRY="1", PROMPTFOO_DISABLE_FILE_LOGGING="true",
        PROMPTFOO_TRACE_MATRIXONE_URL=dsn, ORKAS_VECTOR_MATRIXONE_URL=dsn,
        OPENCLAW_TEAM_REPORT_RUNS_MATRIXONE_URL=env["STEADY_MATRIX_URL"])
    dependencies={"vane":["npm-vane"],"claudemem":["npm-claudemem"],"enclave":["npm-enclave"],"anythingllm":["npm-prisma5"],"deplao":["npm-ogam"],"orkas":["npm-agentsbuilder"],"openclaw":["npm-lmnr","npm-ogam"]}
    if project in dependencies:
        env["NODE_PATH"]=os.pathsep.join(str(root/p/"node_modules") for p in dependencies[project])
    if project=="agentsbuilder":
        package=root/"sources/agentsbuilder/src/packages/oab-vector-store/src"
        shutil.copytree(package,kit/"src",dirs_exist_ok=True)
    if project=="promptfoo":
        import pymysql
        env["PROMPTFOO_TRACE_EVALUATION_BACKEND"]="matrixone"
        with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=name,autocommit=True) as db,db.cursor() as cur:
            cur.execute("CREATE TABLE evals (id VARCHAR(512) PRIMARY KEY)")
            cur.execute("INSERT INTO evals(id) VALUES ('local')")
        (out/"workload-semantics.json").write_text(json.dumps(dict(parent="existing native evals(id), SQLite is unopened",
            write="TraceStore.createTrace and addSpans",read="getTrace default view and getSpans unsanitized assertion view")))
    if project=="lmnr":
        env.pop("DATABASE_URL")
        env["REDIS_URL"]=""
    if project in {"lmnr","helicone"}:
        import pymysql
        if project=="lmnr":
            schema=root/"sources/lmnr/frontend/lib/actions/custom-model-costs/matrixone.sql"
        else:
            proof=next(p for p in sorted((root/"results").glob("case_helicone_*/verified.json")) if p.is_file())
            schema=proof.with_name("matrixone-schema.sql")
        ddl=schema.read_text()
        (out/"schema.sql").write_text(ddl)
        with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=name,autocommit=True) as db,db.cursor() as cur:
            if project=="lmnr":
                cur.execute("CREATE TABLE projects (id CHAR(36) PRIMARY KEY)")
                parents=["00000000-0000-4000-8000-"+f"{i:012x}" for i in [1,*range(3,67)]]
                cur.executemany("INSERT INTO projects(id) VALUES(%s)",[(p,) for p in parents])
                cur.execute("SELECT id FROM projects")
                assert {row[0] for row in cur.fetchall()} == set(parents)
                env["LMNR_BENCH_PROJECT_IDS"]=json.dumps(parents)
                (out/"workload-semantics.json").write_text(json.dumps(dict(write="upsert a distinct pricing model under one of 64 existing projects",read="list a project's pricing actions and check the selected model",cold="each project price list is reopened once per recovery process and all acknowledged models are compared")))
            for statement in ddl.split(";"):
                if statement.strip(): cur.execute(statement)
    if project in {"langwatch","anythingllm","pezzo","langtrace","openlit"}:
        import sqlparse
        import pymysql
        if project=="anythingllm":
            kit=root/"npm-prisma5"
            schema=kit/"matrixone.prisma"
        else:
            kit=kit/"matrixone"
            schema=kit/("schema/schema.prisma" if project=="openlit" else "schema.prisma")
        cli = root/"npm-prisma5/node_modules/.bin/prisma"
        proc = await asyncio.create_subprocess_exec(cli,"migrate","diff","--from-empty","--to-schema-datamodel",schema,"--script",cwd=kit,env=env,stdout=asyncio.subprocess.PIPE)
        ddl, _ = await proc.communicate()
        if proc.returncode:
            raise RuntimeError("Prisma schema generation failed")
        ddl = ddl.decode().replace("utf8mb4_unicode_ci","utf8mb4_bin")
        (out/"schema.sql").write_text(ddl)
        with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=name,autocommit=True) as db, db.cursor() as cur:
            for stmt in sqlparse.split(ddl):
                cur.execute(stmt)
    program=[root/"npm-vane/node_modules/.bin/tsx"]
    if project in {"archon","claudemem"}:
        env.pop("DATABASE_URL")
        program=[root/"npm-claudemem/node_modules/.bin/bun"]
    if project=="vane":
        program+=["--tsconfig",root/"sources/vane/tsconfig.json"]
    if project in {"pezzo","langtrace","enclave"}:
        env.update(TS_NODE_SKIP_PROJECT="true",TS_NODE_COMPILER_OPTIONS=json.dumps(dict(module="commonjs",moduleResolution="node",target="ES2022",experimentalDecorators=True,emitDecoratorMetadata=True,esModuleInterop=True)))
        program=["node","-r",str(root/"npm-enclave/node_modules/ts-node/register/transpile-only")]
    if project in {"librechat","lmnr","helicone","openlit"}:
        program += ["--tsconfig",kit/"tsconfig.json"]
    worker=kit/(root.name+"-steady-worker.ts")
    shutil.copyfile(root/"bench/node-steady-worker.ts",worker)
    async def open_client(label):
        log=(out/(label+"-worker.log")).open("ab",buffering=0)
        client_env=dict(env)
        if project=="deplao" and label.startswith("cold") and env.get("MO_APP_PAYLOAD_BYTES"):
            client_env["MO_COLD_VALUE_RECEIPT"]=str(out/"retained-value.json")
        proc=await asyncio.create_subprocess_exec(*program, worker, project,cwd=kit,env=client_env,
            stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=log)
        return Client(proc,log)
    warm=[await open_client("warm-0")]
    await warm[0].request("write",-1)
    sync_driver=project in {"ogam","openclaw","orkas","deplao"}
    cold_count=4 if project in {"orkas","deplao","ogam"} else 1
    (out/"client-config.json").write_text(json.dumps({"warm_processes":1,"cold_processes":cold_count,"model":"asynchronous application requests"}))
    serial=0
    async def op(kind,i):
        nonlocal serial
        client=warm[serial%len(warm)]
        serial+=1
        await client.request(kind,i if kind=="write" else -1)
    async def cold(ids):
        await asyncio.gather(*(client.close() for client in warm))
        env["RECOVERY_ROW_LIMIT"]=str(len(ids)+129)
        cold_clients=[]
        try:
            for n in range(cold_count):
                client=await open_client("cold" if n==0 else f"cold-{n}")
                cold_clients.append(client)
                await client.request("read",-1)
            progress=out/"cold-progress.json"
            for offset in range(0,len(ids),16):
                batch=ids[offset:offset+16]
                await asyncio.gather(*(cold_clients[n%cold_count].request("read",i) for n,i in enumerate(batch)))
                if (offset//16)%16==0 or offset+len(batch)==len(ids):
                    tmp=progress.with_suffix(".part")
                    tmp.write_text(json.dumps({"checked":offset+len(batch),"expected":len(ids)}))
                    tmp.replace(progress)
        finally:
            await asyncio.gather(*(client.close() for client in cold_clients))
    if project not in {"openclaw","openlit","gruai"}:
        async def lookup(i):
            nonlocal serial
            client=warm[serial%len(warm)]
            serial+=1
            await client.request("read",i)
        op.read_record=lookup
    if sync_driver:
        from serial_clients import configure
        configure(op,warm,open_client,out,cold_count,180)
    return op,cold
