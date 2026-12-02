"""Run Laminar's pricing actions against PostgreSQL, the earlier port and the constrained MatrixOne schema."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import psycopg
import pymysql
from component_trial import dump

def main(database):
    assert re.fullmatch(r"sweep_lmnr_project_integrity_[a-f0-9]{8}_\d+",database)
    root=Path(__file__).resolve().parents[1]
    out=root/"results";folder=out/database
    folder.mkdir()
    source=root/"sources/lmnr-foreign-key"
    project_path=Path("frontend/lib/actions/custom-model-costs")
    fresh=(source/project_path/"matrixone.sql").read_text()
    upgrade=(source/project_path/"migrate-project-foreign-key.sql").read_text()
    original=out/"lmnr-project-integrity/original-pricing.sql"
    if not original.is_file():
        old_source=root/"sources/lmnr"/project_path/"matrixone.sql"
        assert "REFERENCES projects" not in old_source.read_text()
        shutil.copyfile(old_source,original)
    old=original.read_text()
    kit=root/"npm-lmnr"
    script=kit/(root.name+"-project-integrity.ts")
    shutil.copyfile(root/"bench/lmnr-project-integrity.ts",script)
    key=lambda n:f"00000000-0000-4000-8000-{n:012d}"
    initial=f"INSERT INTO projects (id) VALUES ('{key(1)}'),('{key(2)}')"
    rename=f"UPDATE projects SET id='{key(3)}' WHERE id='{key(1)}'"
    delete=f"DELETE FROM projects WHERE id='{key(2)}'"
    def actions(phase,label,env):
        proof=folder/(label+"-"+phase+".json")
        subprocess.run([root/"npm-vane/node_modules/.bin/tsx","--tsconfig",kit/"tsconfig.json",script,phase,proof],
                       env=env,cwd=kit,check=True,timeout=60)
        return json.loads(proof.read_text())
    def lifecycle(label,env,execute):
        write=actions("write",label,env)
        before=actions("read",label+"-before",env)["rows"]
        execute(rename);execute(delete)
        after=actions("read",label+"-after",env)["rows"]
        return dict(write=write,before=before,after=after)
    base_env=dict(os.environ,REDIS_URL="")
    base_env.pop("DATABASE_URL",None)
    base_env.pop("LMNR_COST_MATRIXONE_URL",None)
    with tempfile.TemporaryDirectory(prefix="lm-",dir=root.parent/"home") as runtime:
        os.environ["XDG_RUNTIME_DIR"]=runtime
        from pgserver import get_server
        server=get_server(folder/"pg-ref",cleanup_mode="stop")
        try:
            info=server.get_postmaster_info()
            env=dict(base_env,DATABASE_HOST=str(info.socket_dir),DATABASE_PORT=str(info.port),DATABASE_USERNAME="postgres",DATABASE_DATABASE="postgres")
            with psycopg.connect(host=str(info.socket_dir),port=info.port,user="postgres",dbname="postgres",autocommit=True) as db:
                db.execute("CREATE TABLE projects (id uuid PRIMARY KEY)")
                db.execute(initial)
                db.execute((source/"frontend/lib/db/migrations/0072_redundant_star_brand.sql").read_text().replace("--> statement-breakpoint",""))
                postgres=lifecycle("postgres",env,db.execute)
        finally:server.cleanup()
    def native(db,sql):
        with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=db,autocommit=True) as conn,conn.cursor() as cursor:
            cursor.execute(sql)
    def native_setup(suffix,schema):
        db=database+"_"+suffix
        native(None,"CREATE DATABASE `"+db+"`")
        execute=lambda query:native(db,query)
        execute("CREATE TABLE projects (id CHAR(36) PRIMARY KEY)")
        execute(initial)
        execute(schema)
        return dict(base_env,LMNR_COST_MATRIXONE_URL="mysql://root:111@127.0.0.1:16001/"+db),execute
    env,execute=native_setup("old",old)
    previous=lifecycle("original",env,execute)
    env,execute=native_setup("new",fresh)
    corrected=lifecycle("corrected",env,execute)
    assert previous["write"]["missingParent"]=="accepted"
    assert previous["after"]["1"] and previous["after"]["2"] and previous["after"]["9"] and not previous["after"]["3"]
    assert postgres["write"]["missingParent"]==corrected["write"]["missingParent"]=="rejected"
    assert postgres["write"]["invalidNumbers"]==corrected["write"]["invalidNumbers"]==["-1","Infinity","NaN"]
    assert postgres["before"]==corrected["before"] and postgres["after"]==corrected["after"]
    assert corrected["before"]["1"][0]["costs"]==dict(zero=0,minPositive=5e-324,micro=1.23456789e-8,fraction=0.1,
        safeInteger=9007199254740991,maximum=sys.float_info.max)
    assert postgres["after"]["3"]==postgres["before"]["1"] and all(not postgres["after"][str(n)] for n in [1,2,9])
    env,execute=native_setup("upgrade",old)
    actions("write","upgrade",env)
    retained=actions("read","upgrade-initial",env)
    try:execute(upgrade)
    except pymysql.MySQLError as error:orphan_error=str(error)[:400]
    else:raise AssertionError("Migration allowed an existing orphan")
    assert actions("read","upgrade-rejected",env)==retained
    execute(f"INSERT INTO projects (id) VALUES ('{key(9)}')")
    execute(upgrade)
    assert actions("read","upgrade-applied",env)==retained
    execute(rename);execute(delete)
    migrated=actions("read","upgrade-cascade",env)["rows"]
    assert migrated["3"]==retained["rows"]["1"] and migrated["9"]==retained["rows"]["9"] and not migrated["1"] and not migrated["2"]
    att=json.loads((out/"main-live-verified.json").read_text())
    digest=hashlib.sha256(subprocess.check_output(["git","-C",source,"diff","HEAD"])).hexdigest()
    dump(folder/"verified.json",dict(build=att["sha"],binary_sha256=att["binary_sha256"],candidate_patch_sha256=digest,
         original=previous,postgres=postgres,corrected=corrected,orphaned_migration_error=orphan_error,
         retained_after_rejected_upgrade=True,existing_prices_preserved=True,migrated_after_parent_changes=migrated,
         project_fixture="parent primary keys from the application projects table; parent key update and deletion issued through fixture SQL"))

if __name__=="__main__":main(sys.argv[1])
