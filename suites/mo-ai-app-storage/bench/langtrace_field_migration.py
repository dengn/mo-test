"""Compare exact prompt-field boundaries through Langtrace's Prisma client before and after migration."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import quote

import pymysql
import sqlparse
from component_trial import dump
from payload_fixture import material

def main(database):
    root = Path(__file__).resolve().parents[1]
    assert re.fullmatch(r"sweep_langtrace_prompt_migration_[a-f0-9]{8}_\d+", database)
    folder = root/"results"/database
    folder.mkdir()
    before = (root/"npm-langtrace").resolve()
    revisions=root/"results/langtrace-field-compatibility/revisions.json"
    if revisions.is_file():before=Path(json.loads(revisions.read_text())["original_kit"])
    candidate = (root/"npm-langtrace-longtext").resolve()
    source = root/"sources/langtrace-longtext"
    migration = source/"prisma/matrixone-migrations/001_prompt_text.sql"
    env = dict(os.environ, RAYON_NUM_THREADS="2", TOKIO_WORKER_THREADS="2",
               TS_NODE_SKIP_PROJECT="true", TS_NODE_COMPILER_OPTIONS=json.dumps({"module":"commonjs","moduleResolution":"node","target":"ES2022"}),
               PRISMA_HIDE_UPDATE_MESSAGE="1", PRISMA_GENERATE_SKIP_AUTOINSTALL="1")
    cli = root/"npm-prisma5/node_modules/.bin/prisma"
    program = ["node", "-r", str(root/"npm-enclave/node_modules/ts-node/register/transpile-only"),
               str(root/"bench/langtrace-field-case.cjs")]
    fields = {"name", "description", "value", "note"}
    samples = {191: "a"*191, 192: "b"*192, 262144: material(262144), 1048576: material(1048576)}
    outcomes = {}
    def call(kit, dsn, phase, text=""):
        runenv = dict(env, DATABASE_URL=dsn, POSTGRES_PRISMA_URL=dsn, POSTGRES_URL_NON_POOLING=dsn, LANGTRACE_MATRIXONE_URL=dsn)
        result = subprocess.run([*program, kit, phase], env=runenv, cwd=kit, input=text.encode(),stdout=subprocess.PIPE,check=True,timeout=90)
        return json.loads(result.stdout)
    def verify(kit,dsn,size):
        observed = call(kit,dsn,"read")
        signature = {"bytes":size,"sha256":hashlib.sha256(samples[size].encode()).hexdigest()}
        assert set(observed) == fields and all(value==signature for value in observed.values()), (size, observed)
        return observed
    def attempt(kit,dsn,size,accept,retained):
        codes = call(kit,dsn,"write",samples[size])
        assert set(codes)==fields and all(r["accepted"]==accept for r in codes.values()), codes
        if not accept:assert all(r["code"]=="P2000" for r in codes.values())
        return dict(input_bytes=size, writes=codes, cold=verify(kit,dsn,retained))
    def query_native(db,sql):
        with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=db,autocommit=True) as con,con.cursor() as cursor:
            for statement in sqlparse.split(sql):cursor.execute(statement)
    upgraded=database
    fresh=database+"_new"
    for db in (upgraded,fresh):query_native(None,"CREATE DATABASE `"+db+"`")
    upgrade_url="mysql://root:111@127.0.0.1:16001/"+upgraded
    fresh_url="mysql://root:111@127.0.0.1:16001/"+fresh
    new_kit=candidate/"matrixone"
    subprocess.run([cli,"generate","--schema",new_kit/"schema.prisma"],env=dict(env,LANGTRACE_MATRIXONE_URL=fresh_url),cwd=new_kit,check=True,timeout=90)
    for db,kit in [(upgraded,before/"matrixone"),(fresh,new_kit)]:
        ddl=subprocess.check_output([cli,"migrate","diff","--from-empty","--to-schema-datamodel",kit/"schema.prisma","--script"],
                                    cwd=kit,env=dict(env,LANGTRACE_MATRIXONE_URL=fresh_url),text=True,timeout=90).replace("utf8mb4_unicode_ci","utf8mb4_bin")
        (folder/("before.sql" if db==upgraded else "after.sql")).write_text(ddl)
        query_native(db,ddl)
    with tempfile.TemporaryDirectory(prefix="lt-",dir=root.parent/"home") as socket_root:
        os.environ["XDG_RUNTIME_DIR"]=socket_root
        from pgserver import get_server
        pg=get_server(folder/"pg-ref",cleanup_mode="stop")
        try:
            dsn="postgresql://postgres@localhost/postgres?host="+quote(str(pg.get_postmaster_info().socket_dir),safe="")
            kit=before/"postgres"
            subprocess.run([cli,"db","push","--skip-generate","--schema",kit/"schema.prisma"],cwd=kit,
                           env=dict(env,DATABASE_URL=dsn,POSTGRES_PRISMA_URL=dsn,POSTGRES_URL_NON_POOLING=dsn),check=True,timeout=90)
            call(kit,dsn,"seed")
            outcomes["postgres"]=[attempt(kit,dsn,n,True,n) for n in samples]
        finally:pg.cleanup()
    kit=before/"matrixone"
    call(kit,upgrade_url,"seed")
    outcomes["original"]=[attempt(kit,upgrade_url,191,True,191),attempt(kit,upgrade_url,192,False,191)]
    outcomes["historical_data_after_migration"]=[]
    for _ in range(2):
        query_native(upgraded,migration.read_text())
        outcomes["historical_data_after_migration"].append(verify(new_kit,upgrade_url,191))
    call(new_kit,fresh_url,"seed")
    for name,dsn in [("upgraded",upgrade_url),("fresh",fresh_url)]:
        outcomes[name]=[attempt(new_kit,dsn,n,True,n) for n in samples]
        assert outcomes[name]==outcomes["postgres"]
    att=json.loads((root/"results/main-live-verified.json").read_text())
    outcomes.update(build=att["sha"],binary_sha256=att["binary_sha256"],app_commit=subprocess.check_output(["git","-C",source,"rev-parse","HEAD"],text=True).strip(),
                    candidate_patch_sha256=hashlib.sha256((root/"results/langtrace-field-compatibility/candidate.patch").read_bytes()).hexdigest(),
                    migration_sha256=hashlib.sha256(migration.read_bytes()).hexdigest(),
                    fresh_process_per_write_and_read=True, sentinel_retained=True)
    dump(folder/"verified.json",outcomes)
if __name__=="__main__":main(sys.argv[1])
