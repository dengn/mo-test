import contextlib,json,os,shutil,subprocess
from pathlib import Path
from urllib.parse import quote
from sqlalchemy.engine import make_url

REFERENCE_BACKEND="postgres"
async def exercise(url,out,kind):
    """Helicone's AlertStore validates cost alert rules for AI inference, persists thresholds, recipient arrays and filters, and performs organization-scoped soft deletes. Cold Node clients compare the original pg-promise database path with MatrixOne."""
    root=Path(__file__).resolve().parents[1];kit=root/"npm-helicone"
    source=root/"sources/helicone";jawn=source/"valhalla/jawn"
    for f in ("lib/stores/AlertStore.ts","lib/stores/matrixoneAlertDb.ts","lib/stores/baseStore.ts","lib/shared/db/dbExecute.ts","lib/shared/db/pgpClient.ts","packages/common/result.ts"):
        dest=kit/"src"/f;dest.parent.mkdir(exist_ok=True,parents=True);shutil.copyfile(jawn/"src"/f,dest)
    for f in ("filters/alerts.ts","secrets/SecretManager.ts"):
        dest=kit/"packages"/f;dest.parent.mkdir(exist_ok=True,parents=True);shutil.copyfile(source/"packages"/f,dest)
    (kit/"tsconfig.json").write_text(json.dumps({"compilerOptions":{"baseUrl":".","paths":{"@helicone-package/*":["packages/*"]}}}))
    shutil.copyfile(root/"bench/helicone-case.ts",kit/"case.ts")
    db=make_url(url);receipt=out/(kind+"-alerts.json");env=dict(os.environ)
    with contextlib.ExitStack() as stack:
        if kind=="postgres":
            os.environ["XDG_RUNTIME_DIR"]=str(out)
            from pgserver import get_server
            import psycopg2
            pg=get_server(out/"pg-ref",cleanup_mode="stop");stack.callback(pg.cleanup)
            dsn="postgresql://postgres@localhost/postgres?host="+quote(str(pg.get_postmaster_info().socket_dir),safe="")
            con=stack.enter_context(contextlib.closing(psycopg2.connect(dsn)));con.autocommit=True;env["SUPABASE_DATABASE_URL"]=dsn
            ident="UUID DEFAULT gen_random_uuid()";jsoncol="JSONB";arr="TEXT[]";group="grouping"
        else:
            import pymysql
            dsn=db.set(drivername="mysql").render_as_string(hide_password=False);env["HELICONE_MATRIXONE_ALERTS_URL"]=dsn
            con=stack.enter_context(pymysql.connect(host=db.host,port=db.port,user=db.username,password=db.password,database=db.database,autocommit=True))
            ident="CHAR(36)";jsoncol=arr="JSON";group="`grouping`"
        schema=[f"CREATE TABLE alert(id {ident} PRIMARY KEY, org_id VARCHAR(40), metric VARCHAR(80),threshold DOUBLE PRECISION,time_window VARCHAR(64),time_block_duration BIGINT,emails {arr}, status VARCHAR(30), name VARCHAR(255),soft_delete BOOLEAN,created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,minimum_request_count BIGINT,slack_channels {arr}, filter {jsoncol},percentile DOUBLE PRECISION,{group} VARCHAR(64), grouping_is_property BOOLEAN,aggregation VARCHAR(64))","CREATE TABLE alert_history(id VARCHAR(40),org_id VARCHAR(40),alert_id VARCHAR(40),alert_start_time TIMESTAMP,alert_end_time TIMESTAMP,alert_metric VARCHAR(80),alert_name VARCHAR(255),triggered_value DOUBLE PRECISION,status VARCHAR(30),soft_delete BOOLEAN,created_at TIMESTAMP,updated_at TIMESTAMP)"]
        (out/(kind+"-schema.sql")).write_text(";\n".join(schema)+";\n")
        with con.cursor() as cur:
            for stmt in schema:cur.execute(stmt)
        for phase in ("warm","cold"):
            subprocess.run([root/"npm-vane/node_modules/.bin/tsx","--tsconfig",kit/"tsconfig.json",kit/"case.ts",phase,receipt],cwd=kit,env=env,timeout=80,check=True)
    return json.loads(receipt.read_text())
