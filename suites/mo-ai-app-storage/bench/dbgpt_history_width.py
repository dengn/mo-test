"""Compare DB-GPT's four chat-history TEXT fields through the DAO and message store on fresh and upgraded databases."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from component_trial import dump

ROOT = Path(__file__).resolve().parents[1]
SIZES = (65534,65535,65536,1048576)
FIELDS = ("summary","messages","message_ids","message_detail")


def exercise(phase, folder, label):
    source = Path(os.environ["DBGPT_CASE_SOURCE"])
    for package in ("dbgpt-core","dbgpt-ext"):
        sys.path.insert(0, str(source/"packages"/package/"src"))
    from dbgpt.core.interface.message import MessageStorageItem,MessageIdentifier
    from dbgpt.storage.chat_history import ChatHistoryDao,ChatHistoryEntity,ChatHistoryMessageEntity
    from dbgpt.storage.chat_history.storage_adapter import DBMessageStorageItemAdapter
    from dbgpt.storage.metadata import DatabaseManager
    from dbgpt.storage.metadata.db_storage import SQLAlchemyStorage
    from dbgpt.util.serialization.json_serialization import JsonSerializer

    manager=DatabaseManager()
    manager.init_db(os.environ["DBGPT_CASE_URL"])
    dao=ChatHistoryDao(manager)
    adapter=DBMessageStorageItemAdapter()
    messages=SQLAlchemyStorage(manager,ChatHistoryMessageEntity,adapter,JsonSerializer())

    def item(uid,content):
        return MessageStorageItem(uid,0,{"type":"human","data":{"content":content},"round_index":1})
    def render(field,uid,body):
        if field=="messages":return json.dumps([{"role":"user","content":body}],ensure_ascii=False)
        if field=="message_detail":return adapter.to_storage_format(item(uid,body)).message_detail
        if field=="message_ids":return MessageIdentifier("source-"+body,0).str_identifier
        return body
    def values(field,uid,length):
        prefix="资料🪶"
        needed=length-len(render(field,uid,prefix).encode())
        body=prefix+("abcdefgh"*((needed+7)//8))[:needed]
        encoded=render(field,uid,body)
        assert len(encoded.encode())==length, (field,length,len(encoded.encode()))
        return body,encoded
    def history(uid,**kwargs):
        data=dict(conv_uid=uid,chat_mode="chat_normal",summary="seed summary",messages=None,message_ids=None,user_name="u",sys_code="s")
        return ChatHistoryEntity(**dict(data,**kwargs))

    journal=folder/(label+"-writes.json")
    if phase=="init":
        from sqlalchemy.schema import CreateTable
        from sqlalchemy.dialects import mysql,postgresql,sqlite
        for entity in (ChatHistoryEntity,ChatHistoryMessageEntity):entity.__table__.create(manager.engine)
        ddl={name:[str(CreateTable(e.__table__).compile(dialect=d)) for e in (ChatHistoryEntity,ChatHistoryMessageEntity)]
             for name,d in (("sqlite",sqlite.dialect()),("mysql",mysql.dialect()),("postgresql",postgresql.dialect()))}
        dump(folder/(label+"-portable-ddl.json"),ddl)
        assert dao.raw_update(history("seed"))
        messages.save(item("seed","seed detail"))
    elif phase=="write":
        rows=[]
        for field in FIELDS:
            for size in SIZES:
                uid=f"{field}-{size}"
                body,encoded=values(field,uid,size)
                record=dict(field=field,size=size,uid=uid,sha256=hashlib.sha256(encoded.encode()).hexdigest())
                try:
                    if field=="message_detail":messages.save(item(uid,body))
                    else:assert dao.raw_update(history(uid,**{field:encoded}))
                    record["accepted"]=True
                except Exception as error:
                    original=getattr(error,"orig",error)
                    record.update(accepted=False,code=original.args[0] if original.args else None,error=str(original)[:240])
                    if record["code"]!=1406:raise
                rows.append(record)
                dump(journal,rows)
    elif phase=="read":
        seed=dao.get_by_uid("seed")
        assert seed.summary=="seed summary" and seed.messages is None and seed.message_ids is None
        assert messages.load(MessageIdentifier("seed",0),MessageStorageItem).message_detail["data"]["content"]=="seed detail"
        retained=0
        for row in json.loads(journal.read_text()):
            field,uid=row["field"],row["uid"]
            if field=="message_detail":
                obj=messages.load(MessageIdentifier(uid,0),MessageStorageItem)
                encoded=adapter.to_storage_format(obj).message_detail if obj is not None else None
            else:
                obj=dao.get_by_uid(uid)
                encoded=getattr(obj,field) if obj is not None else None
            if row["accepted"]:
                assert encoded is not None and hashlib.sha256(encoded.encode()).hexdigest()==row["sha256"],(field,uid)
                retained+=1
            else:assert obj is None,(field,uid)
        dump(folder/(label+"-cold.json"),dict(exact_values=retained,seed_and_nullable_fields_preserved=True))
    else:raise ValueError(phase)
    manager.engine.dispose()


def measure(stage):
    import pymysql
    from measurement_window import MeasurementWindow
    from workload_metadata import snapshot
    from app_sweep import create
    assert re.fullmatch(r"sweep_dbgpt_history_width_[0-9a-f]{8}_\d+",stage)
    out=ROOT/"results"
    folder=out/stage;folder.mkdir()
    window=MeasurementWindow(folder)
    att=json.loads(subprocess.check_output([ROOT/"venv/bin/python",ROOT/"bench/main_ready.py"],text=True))
    assert stage.startswith("sweep_dbgpt_history_width_"+att["sha"][:8]+"_")
    create(stage);snapshot("dbgpt",folder,"chat-history field widths and existing column migration")
    baseline=ROOT.parent/"sources/dbgpt"
    candidate=ROOT/"sources/dbgpt-history-text"
    def run(label,source,url,phases):
        env=dict(os.environ,PYTHONPATH=str(ROOT.parent/"matrixone-sqlalchemy"),DBGPT_CASE_SOURCE=str(source),DBGPT_CASE_URL=url,
                 OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1")
        for phase in phases:
            with (folder/(label+"-"+phase+".log")).open("xb") as log:
                subprocess.run([ROOT/"dbgpt-venv/bin/python",Path(__file__),phase,folder,label],env=env,cwd=source,
                               stdout=log,stderr=subprocess.STDOUT,check=True,timeout=180)
    run("sqlite",baseline,"sqlite:///"+str(folder/"stock.sqlite"),("init","write","read"))
    sql=(candidate/"packages/dbgpt-core/src/dbgpt/storage/chat_history/migrations/matrixone_history_text.sql").read_text().splitlines()
    configs=dict(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True)
    for label,src in (("old",baseline),("fresh",candidate),("upgrade",baseline)):
        db=stage+"_"+label
        with pymysql.connect(**configs) as con,con.cursor() as cur:cur.execute("CREATE DATABASE `"+db+"`")
        url="matrixone+pymysql://root:111@127.0.0.1:16001/"+db
        run(label,src,url,("init",))
        if label=="upgrade":
            with pymysql.connect(**configs,database=db) as con,con.cursor() as cur:
                def indexes():
                    result={}
                    for table in ("chat_history","chat_history_message"):
                        cur.execute("SHOW INDEX FROM "+table)
                        result[table]=sorted((r[1],r[2],r[3],r[4]) for r in cur.fetchall())
                    return result
                before=indexes()
                for _ in range(2):
                    for statement in sql:cur.execute(statement)
                after=indexes()
                assert before==after
                dump(folder/"upgrade-indexes.json",dict(before=before,after=after))
            src=candidate
        run(label,src,url,("write","read"))
    def values(label):return json.loads((folder/(label+"-writes.json")).read_text())
    stock,old,fresh,upgrade=map(values,("sqlite","old","fresh","upgrade"))
    assert stock==fresh==upgrade and all(r["accepted"] for r in stock)
    assert all(r["accepted"]==(r["size"]<=65535) for r in old)
    assert json.loads((folder/"old-portable-ddl.json").read_text())==json.loads((folder/"fresh-portable-ddl.json").read_text())
    patch=subprocess.check_output(["git","-C",candidate,"diff","HEAD"])
    dump(folder/"verified.json",dict(build=att["sha"],binary_sha256=att["binary_sha256"],app_commit=subprocess.check_output(
         ["git","-C",candidate,"rev-parse","HEAD"],text=True).strip(),candidate_sha256=hashlib.sha256(patch).hexdigest(),
         fields=FIELDS,source_reference="SQLite",sizes_bytes=SIZES,old_last_accepted_bytes=65535,old_first_rejected_bytes=65536,
         fresh_and_upgraded_verified_through_bytes=max(SIZES),portable_ddl_equal=["sqlite","mysql","postgresql"],
         all_indexes_unchanged=True,existing_schema_upgraded_twice=True))
    window.done()


if __name__=="__main__":
    if len(sys.argv)==2:measure(sys.argv[1])
    else:exercise(sys.argv[1],Path(sys.argv[2]),sys.argv[3])
