"""Grow task payloads on one migrated Label Studio instance and recheck earlier annotations after rejection."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time

from app_sweep import create
from component_trial import dump
from django_steady import setup
from load_environment import sample
from measurement_window import MeasurementWindow
from payload_fixture import FIELDS,material
from resources import resource_limit
from workload_metadata import snapshot

def main(database):
    assert re.fullmatch(r"sweep_labelstudio_task_payload_[a-f0-9]{8}_\d+",database)
    root=Path(__file__).resolve().parents[1]
    out=root/"results"
    att=json.loads((out/"main-live-verified.json").read_text())
    tag=att["sha"][:8]
    aggregate=out/("payload_labelstudio_"+tag)
    aggregate.mkdir(exist_ok=True)
    folder=out/database
    folder.mkdir()
    snapshot("labelstudio",folder,"payload")
    window=MeasurementWindow(folder)
    create(database)
    put,get,close=setup("labelstudio",root,database,folder)
    from django.db.backends.signals import connection_created
    from tasks.models import Task,Annotation
    sessions=[]
    def opened(sender,connection,**kwargs):
        sessions.append(int(connection.connection.thread_id()))
    connection_created.connect(opened, weak=False)
    def counts():
        try:return {"tasks":Task.objects.count(),"annotations":Annotation.objects.count()}
        finally:close()
    def read(key,size):
        os.environ["MO_APP_PAYLOAD_BYTES"]=str(size)
        before=len(sessions)
        value=get(key).encode()
        assert len(sessions)>before and len(value)==size
        return dict(bytes=size,sha256=hashlib.sha256(value).hexdigest(),session=sessions[-1])
    put(-1)
    levels=[]
    accepted=[]
    stop=None
    for index,size in enumerate((64,1024,4096,16384,65536,262144,1048576,4194304,16777216,33554432,67108864)):
        guard=resource_limit(folder)
        if guard:
            stop=guard
            break
        os.environ["MO_APP_PAYLOAD_BYTES"]=str(size)
        expected=hashlib.sha256(material(size).encode()).hexdigest()
        row=dict(project="labelstudio",sized_field=FIELDS["labelstudio"],bytes=size,sha256=expected,write_ack=False,
                 cold_verified=False,folder=folder.name,log="size-"+folder.name+".log",environment=sample(folder))
        start=time.monotonic()
        before=counts()
        try:
            put(index)
        except Exception as err:
            row["error"]=str(err)[:1200]
            row["write_seconds"]=time.monotonic()-start
            row["before_counts"],row["after_counts"]=before,counts()
            window.recovery()
            row["retained_after_rejection"]=[]
            for key,amount,digest in accepted:
                reread=read(key,amount)
                assert reread["sha256"]==digest
                row["retained_after_rejection"].append(reread)
            assert get(-1)=="样本-1"
            stop="application or database rejected task insertion; earlier records reconciled"
        else:
            row.update(write_ack=True,write_seconds=time.monotonic()-start,write_session=sessions[-1])
            start=time.monotonic()
            proof=read(index,size)
            assert proof["sha256"]==expected and proof["session"]!=row["write_session"]
            row.update(cold_verified=True,cold_seconds=time.monotonic()-start,cold_session=proof["session"])
            accepted.append((index,size,expected))
        levels.append(row)
        dump(aggregate/"levels.json",levels)
        if stop:break
    if not levels:raise RuntimeError(stop or "No task could be tested")
    stop=stop or "64 MiB per-field harness ceiling"
    dump(folder/"verified.json",dict(build=att["sha"],binary_sha256=att["binary_sha256"],levels=len(levels),
          field=FIELDS["labelstudio"],accepted_bytes=[n for _,n,_ in accepted],stop=stop,
          physical_sessions=len(set(sessions)),final_counts=counts(),seed_verified=get(-1)=="样本-1"))
    dump(aggregate/"boundary.json",dict(project="labelstudio",build=att["sha"],sized_field=FIELDS["labelstudio"],
          largest_cold_verified_bytes=max((n for _,n,_ in accepted),default=0),last_tested_bytes=levels[-1]["bytes"],boundary=stop,levels=len(levels)))
    window.done()
    close()

if __name__=="__main__":main(sys.argv[1])
