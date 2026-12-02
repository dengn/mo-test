"""Test exact encoded field widths for Chatbox image histories in new and upgraded databases."""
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
from payload_fixture import material
from workload_metadata import snapshot

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"results"
FIELDS={"prompt","reference_images","generated_images","generated_image_thumbnails","parent_id","error","error_code","source"}
FILES=("src/renderer/storage/SQLiteImageGenerationStorage.ts","src/renderer/storage/image-history.node.ts",
       "packages/chatbox-core/src/persistence/capacitor-compatible-schema.ts")


def columns(db):
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=db) as conn,conn.cursor() as cursor:
        cursor.execute("SHOW COLUMNS FROM image_generation")
        return {r[0]:(r[1].lower(),r[2]) for r in cursor}


def main(stage):
    att=json.loads((OUT/"main-live-verified.json").read_text())
    assert stage.startswith("sweep_chatbox_history_"+att["sha"][:8]+"_")
    folder=OUT/stage;folder.mkdir()
    change=OUT/"chatbox-history-payload";driver=json.loads((change/"driver.json").read_text())
    snapshot("chatbox",folder,"original SQLite, old and revised MatrixOne image history, eight encoded data fields")
    with (OUT/".measurement-window.lock").open("a") as gate,tempfile.TemporaryDirectory() as tmp:
        fcntl.flock(gate,fcntl.LOCK_EX)
        files=Path(tmp)
        for size in (65535,65536,1048576):(files/str(size)).write_text(material(size))
        for label,src in (("old",ROOT.parent/"sources/chatbox"),("new",ROOT/"sources/chatbox-history-payload")):
            kit=files/label
            for name in FILES:
                dest=kit/name
                dest.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(src/name,dest)
            (kit/"node_modules").symlink_to(ROOT/"npm-chatbox-history-payload/node_modules")
            shutil.copyfile(ROOT/"bench/chatbox-history-payload.ts",kit/"case.ts")
        def run(backend,src,db,mode,variant):
            label="-".join([backend,mode,variant]);kit=files/src
            uri=(files/"upstream.sqlite").as_uri() if backend=="sqlite" else "matrixone://root:111@127.0.0.1:16001/"+db
            receipt=folder/(label+".json")
            with (folder/(label+".log")).open("xb") as log:
                subprocess.run([ROOT/"npm-vane/node_modules/.bin/tsx",kit/"case.ts",uri,mode,variant,files,receipt],env=os.environ,
                               cwd=kit,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=120)
            return json.loads(receipt.read_text())
        legacy=stage+"_legacy"
        create(legacy);create(stage)
        run("sqlite","old",stage,"write","reference")
        reference=run("sqlite","old",stage,"read","reference")
        run("matrixone","old",legacy,"write","legacy")
        original=run("matrixone","old",legacy,"read","legacy")
        assert len(original)==8 and all(reference[k]==v for k,v in original.items())
        before=columns(legacy)
        assert all(before[f][0]=="text" for f in FIELDS)
        assert run("matrixone","new",legacy,"read","inherited")==original
        after=columns(legacy)
        assert after=={k:("longtext" if k in FIELDS else typ,nullable) for k,(typ,nullable) in before.items()}
        # The application creates each ID once. Delete only previously validated legacy rows
        # before replaying the complete 24-record input into the upgraded schema.
        with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=legacy,autocommit=True) as conn,conn.cursor() as cur:
            cur.execute("DELETE FROM image_generation WHERE id IN ("+",".join(["%s"]*len(original))+")",list(original))
            assert cur.rowcount==len(original)
        for db,label in ((legacy,"upgraded"),(stage,"fresh")):
            run("matrixone","new",db,"write",label)
            assert run("matrixone","new",db,"read",label)==reference and columns(db)==after
    dump(folder/"verified.json",dict(project="chatbox",build=att["sha"],binary_sha256=att["binary_sha256"],reference="upstream SQLite schema and Chatbox image history API",
        driver=driver["locked"],fields=sorted(FIELDS),matched=reference,old_last_accepted_bytes=65535,old_first_rejected_bytes=65536,
        fresh_and_upgraded_verified_bytes=1048576,original_rows_recovered_before_replay=8,reference_records=24,
        before_patch_sha256=hashlib.sha256((change/"baseline.patch").read_bytes()).hexdigest(),
        after_patch_sha256=hashlib.sha256((change/"candidate.patch").read_bytes()).hexdigest()))


if __name__=="__main__":main(sys.argv[1])
