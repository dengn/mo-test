"""Compare vector-store content, upgrades, full vectors and nearest results on SQLite and MatrixOne."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import pymysql
from app_sweep import create
from component_trial import dump
from workload_metadata import snapshot
from payload_fixture import material

ROOT=Path(__file__).resolve().parents[1]
OLD=ROOT.parent/"sources/agentsbuilder"
NEW=ROOT/"sources/agentsbuilder-wide-content"
LIB=Path("src/packages/oab-vector-store/src")


def column(database):
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=database) as db,db.cursor() as cursor:
        cursor.execute("SHOW COLUMNS FROM oab_vector_entries")
        return next(row[1].lower() for row in cursor if row[0]=="content")


def main(stage):
    out=ROOT/"results"
    att=json.loads((out/"main-live-verified.json").read_text())
    assert stage.startswith("sweep_agentsbuilder_content_"+att["sha"][:8]+"_")
    folder=out/stage;folder.mkdir()
    change=out/"agentsbuilder-content-width"
    snapshot("agentsbuilder",folder,"upstream SQLite, old and new native vector-store content and existing database upgrade")
    with (out/".measurement-window.lock").open("a") as gate,tempfile.TemporaryDirectory(prefix="oab-content-") as scratch:
        fcntl.flock(gate,fcntl.LOCK_EX)
        files=Path(scratch)
        for size in (65535,65536,1048576):
            (files/str(size)).write_text(material(size))
        for path,label in ((OLD,"old"),(NEW,"new")):
            temp=files/label
            shutil.copytree(path/LIB,temp/"src")
            (temp/"node_modules").symlink_to(ROOT/"npm-agentsbuilder/node_modules",target_is_directory=True)
            shutil.copyfile(ROOT/"bench/agentsbuilder-content-case.ts",temp/"case.ts")
        def run(backend,version,db,phase,variant):
            kit=files/version
            label=backend+"-"+variant+"-"+phase
            target=folder/(label+".json")
            env=dict(os.environ,VECTOR_STORE_ENGINE=backend,VECTOR_STORE_MATRIXONE_URL="mysql://root:111@127.0.0.1:16001/"+db)
            with (folder/(label+".log")).open("xb") as log:
                subprocess.run([ROOT/"npm-vane/node_modules/.bin/tsx",kit/"case.ts",phase,variant,files,target],
                    env=env,cwd=kit,stdout=log,stderr=subprocess.STDOUT,timeout=100,check=True)
            return json.loads(target.read_text())
        legacy=stage+"_legacy"
        create(legacy);create(stage)
        run("sqlite","old",stage,"write","reference")
        reference=run("sqlite","old",stage,"read","reference")
        run("matrixone","old",legacy,"write","legacy")
        before=run("matrixone","old",legacy,"read","legacy")
        assert column(legacy)=="text" and before["document-65535"]==reference["document-65535"]
        for db,label in ((legacy,"upgraded"),(stage,"new")):
            if label=="upgraded":
                # Verify that the pre-migration acknowledged content is preserved before any new writes.
                inherited=run("matrixone","new",db,"read","inherited")
                assert inherited==before and column(db)=="longtext"
            run("matrixone","new",db,"write",label)
            cold=run("matrixone","new",db,"read",label)
            assert cold==reference and column(db)=="longtext"
        dump(folder/"verified.json",dict(project="agentsbuilder",build=att["sha"],binary_sha256=att["binary_sha256"],
                 reference="upstream SQLite/SQLite-vec",content=reference,baseline_last_accepted_bytes=65535,
                 baseline_rejected_bytes=[65536,1048576],fresh_and_upgraded_verified_bytes=1048576,
                 baseline_patch=hashlib.sha256((change/"baseline.patch").read_bytes()).hexdigest(),
                 candidate_patch=hashlib.sha256((change/"candidate.patch").read_bytes()).hexdigest()))


if __name__=="__main__":main(sys.argv[1])
