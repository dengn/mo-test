import json,os
from pathlib import Path
from superduper import superduper,Table
from superduper.base.build import _DataBackendLoader
from superduper.base.schema import Schema
from superduper.base.query import Query
import sys

db=superduper(os.environ["SUPERDUPER_CASE_URL"],initialize_cluster=False)
name="predictions"
if sys.argv[1]=="warm":
    db.apply(Table(identifier=name,fields={"id":"str","label":"str","score":"float"}),force=True)
    db[name].insert([{"id":"r1","label":"原稿","score":0.25},{"id":"r2","label":"复核","score":0.75},{"id":"old","label":"删除","score":0.1}])
    db.databackend.update(name,{"id":"r1"},"label","已复核 🪶")
    db.databackend.delete(name,{"id":"old"})
else:
    rows=db[name].select("id","label","score").execute()
    result=sorted([[r["id"],r["label"],float(r["score"])] for r in rows])
    assert result==[["r1","已复核 🪶",.25],["r2","复核",.75]],result
    Path(os.environ["SUPERDUPER_RECEIPT"]).write_text(json.dumps(result,ensure_ascii=False))
