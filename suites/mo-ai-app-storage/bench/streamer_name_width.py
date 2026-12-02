"""Compare indexed product names on the project's PostgreSQL backend, both adapters and an upgrade."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import pymysql
from component_trial import dump
from workload_metadata import snapshot

def main(stage):
    root=Path(__file__).resolve().parents[1];base=root.parent;out=root/"results"
    assert re.fullmatch(r"sweep_streamer_name_width_[a-f0-9]{8}_[0-9]+",stage)
    folder=out/stage;folder.mkdir()
    previous=base/"sources/streamer";candidate=root/"sources/streamer-product-names"
    env=dict(os.environ,PYTHONPATH=str(base/"matrixone-sqlalchemy"),STREAMER_PG_DRIVER_PATH=str(next((root/"lmnr-venv/lib").glob("python*/site-packages"))))
    def run(label,src,url,phases):
        for phase in phases:
            with (folder/(label+"-"+phase+".log")).open("wb") as log:
                subprocess.run([root/"streamer-venv/bin/python",root/"bench/streamer_name_case.py",phase,folder,label],cwd=src,
                               env=dict(env,STREAMER_CASE_SOURCE=str(src),STREAMER_DATABASE_URL=url),stdout=log,stderr=subprocess.STDOUT,check=True,timeout=180)
    with (out/".measurement-window.lock").open("a") as gate:
        fcntl.flock(gate,fcntl.LOCK_EX)
        att=json.loads(subprocess.check_output([root/"venv/bin/python",root/"bench/main_ready.py"],text=True));snapshot("streamer",folder,"indexed-product-name-width")
        dump(folder/"service-identity.json",att)
        driver=env["STREAMER_PG_DRIVER_PATH"];sys.path.append(driver)
        from sqlalchemy.engine import URL
        with tempfile.TemporaryDirectory(prefix="product-",dir=base/"home") as sockdir:
            os.environ["XDG_RUNTIME_DIR"]=sockdir
            from pgserver import get_server
            server=get_server(folder/"pg-ref",cleanup_mode="stop")
            try:
                info=server.get_postmaster_info()
                pg=URL.create("postgresql+psycopg",username="postgres",database="postgres",query={"host":str(info.socket_dir),"port":str(info.port)}).render_as_string(hide_password=False)
                run("postgres",candidate,pg,["init","write","read"])
            finally:server.cleanup()
        run("sqlite",candidate,"sqlite:///"+str(folder/"products.sqlite"),["init","write","read"])
        def native(db,sql):
            with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=db,autocommit=True) as con,con.cursor() as cur:
                cur.execute(sql)
        migration=(candidate/"server/base/database/migrations/matrixone_product_name.sql").read_text()
        for label,src in (("old",previous),("fresh",candidate),("upgrade",previous)):
            name=stage+"_"+label;native(None,"CREATE DATABASE `"+name+"`")
            url="matrixone+pymysql://root:111@127.0.0.1:16001/"+name
            run(label,src,url,["init"])
            if label=="upgrade":
                native(name,migration);native(name,migration);src=candidate
            run(label,src,url,["write","read"])
        def signatures(label):
            return {(r["kind"],r["characters"]):r["accepted"] for r in json.loads((folder/(label+"-writes.json")).read_text())["rows"]}
        old,fresh,postgres,sqlite=map(signatures,("old","fresh","postgres","sqlite"))
        assert all(sqlite.values())
        assert all(old[("ascii",n)]==old[("wide",n)]==(n==255) for n in (255,256))
        assert fresh==signatures("upgrade")
        assert all(accepted==(num<=16383) for (kind,num),accepted in fresh.items())
        assert all(postgres[(kind,n)] for kind in ("wide","ascii") for n in (255,256))
        assert postgres[("ascii",1024)] and postgres[("prefix-a",4096)] and postgres[("prefix-b",4096)]
        patch=subprocess.check_output(["git","-C",candidate,"diff","HEAD"])
        dump(folder/"verified.json",dict(build=att["sha"],binary_sha256=att["binary_sha256"],candidate_sha256=hashlib.sha256(patch).hexdigest(),
             app_commit=subprocess.check_output(["git","-C",candidate,"rev-parse","HEAD"],text=True).strip(),old_indexed_name_max_characters=255,
             native_max_characters=16383,native_first_rejected_characters=16384,accepted_multibyte_bytes=3*16383,
             existing_schema_migrated_twice=True,distinct_names_with_4095_matching_characters=True,duplicates_rejected_all_backends=True,
             reference="PostgreSQL default (indexed names also subject to index row size); SQLite",
             postgres=[dict(kind=k,characters=n,accepted=v) for (k,n),v in postgres.items()]))
if __name__=="__main__":main(sys.argv[1])
