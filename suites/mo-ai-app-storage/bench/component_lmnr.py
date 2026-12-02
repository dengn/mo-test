import contextlib,json,os,shutil,subprocess
from pathlib import Path
from sqlalchemy.engine import make_url
REFERENCE_BACKEND="postgres"
async def exercise(url,out,kind):
    """Laminar's custom model pricing actions save, rename, copy and delete project-specific provider rates, refuse duplicate pricing and enforce the project boundary. Fresh TypeScript processes compare both projects against PostgreSQL."""
    root=Path(__file__).resolve().parents[1]
    kit=root/"npm-lmnr";src=root/"sources/lmnr/frontend"
    for folder in ("lib/actions/custom-model-costs","lib/db/migrations"):
        (kit/folder).mkdir(parents=True,exist_ok=True)
    for file in [*list((src/"lib/actions/custom-model-costs").glob("*.ts")),src/"lib/db/drizzle.ts",src/"lib/db/migrations/schema.ts",src/"lib/db/migrations/relations.ts",src/"lib/api/errors.ts",src/"lib/cache.ts"]:
        dest=kit/file.relative_to(src);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(file,dest)
    shutil.copyfile(root/"bench/lmnr-case.ts",kit/"case.ts")
    (kit/"tsconfig.json").write_text(json.dumps({"compilerOptions":{"baseUrl":".","paths":{"@/*":["./*"]}}}))
    env=dict(os.environ,REDIS_URL="")
    receipt=out/(kind+"-costs.json")
    with contextlib.ExitStack() as stack:
        if kind=="postgres":
            os.environ["XDG_RUNTIME_DIR"]=str(out)
            from pgserver import get_server
            import psycopg
            ref=get_server(out/"pg-ref",cleanup_mode="stop");stack.callback(ref.cleanup)
            info=ref.get_postmaster_info()
            env.update(DATABASE_HOST=str(info.socket_dir),DATABASE_PORT=str(info.port),DATABASE_USERNAME="postgres",DATABASE_DATABASE="postgres")
            with psycopg.connect(host=str(info.socket_dir),port=info.port,user="postgres",dbname="postgres",autocommit=True) as sql:
                sql.execute("CREATE TABLE projects(id uuid PRIMARY KEY)")
                sql.execute("INSERT INTO projects VALUES ('00000000-0000-4000-8000-000000000001'),('00000000-0000-4000-8000-000000000002')")
                sql.execute((src/"lib/db/migrations/0072_redundant_star_brand.sql").read_text().replace('--> statement-breakpoint',''))
        else:
            import pymysql
            db=make_url(url);env["LMNR_COST_MATRIXONE_URL"]=db.set(drivername="mysql").render_as_string(hide_password=False)
            with pymysql.connect(host=db.host,port=db.port,user=db.username,password=db.password,database=db.database,autocommit=True) as conn,conn.cursor() as cur:
                cur.execute("CREATE TABLE projects (id CHAR(36) PRIMARY KEY)")
                cur.execute("INSERT INTO projects VALUES ('00000000-0000-4000-8000-000000000001'),('00000000-0000-4000-8000-000000000002')")
                cur.execute((src/"lib/actions/custom-model-costs/matrixone.sql").read_text())
        for phase in ("warm","cold"):
            subprocess.run([root/"npm-vane/node_modules/.bin/tsx","--tsconfig",kit/"tsconfig.json",kit/"case.ts",phase,receipt],cwd=kit,env=env,check=True,timeout=70)
    return json.loads(receipt.read_text())
