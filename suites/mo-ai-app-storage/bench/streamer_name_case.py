"""Exercise the product repository in one fresh process per write or verification stage."""
import asyncio
import base64
import hashlib
import json
import os
from pathlib import Path
import sys

size_cases=[("ascii",254),("ascii",255),("ascii",256),("ascii",1024),("ascii",2048),("ascii",4096),
            ("ascii",16383),("ascii",16384),("wide",255),("wide",256),("wide",16383),("wide",16384),
            ("repeat",32768),("prefix-a",4096),("prefix-b",4096)]

def value(kind,length):
    if kind.startswith("prefix-"):return "p"*(length-1)+kind[-1]
    if kind=="wide":return "茶"*(length-1)+"叶"
    if kind=="repeat":return "z"*length
    return base64.b64encode(hashlib.shake_256(str(length).encode()).digest(length))[:length].decode()

def main(phase,folder,label):
    folder=Path(folder)
    source=Path(os.environ["STREAMER_CASE_SOURCE"]);sys.path.insert(0,str(source))
    sys.path.append(os.environ["STREAMER_PG_DRIVER_PATH"])
    from sqlmodel import Session
    from server.base.database import init_db,product_db
    from server.base.models.user_model import UserInfo
    from server.base.models.product_model import ProductInfo
    from server.base.models import streamer_info_model,streamer_room_model
    engine=init_db.DB_ENGINE
    def product(number,name):
        return ProductInfo(product_id=number,product_name=name,product_class="茶",heighlights="口感",image_path="/fixture",instruction="/tea",
                           departure_place="杭州",delivery_company="local",selling_price=12.5,amount=9,user_id=1)
    def insert(number,name):
        try:
            result=product_db.create_or_update_db_product_by_id(0,product(number,name),1)
            assert result
            return dict(accepted=True)
        except Exception as exc:
            original=getattr(exc,"orig",exc)
            return dict(accepted=False,error=type(original).__name__,code=str(getattr(original,"sqlstate","") or original.args[0])[:180],
                        message=str(original)[:300])
    journal=folder/(label+"-writes.json")
    if phase=="init":
        for model in (UserInfo,ProductInfo):model.__table__.create(engine)
        with Session(engine) as db:
            db.add(UserInfo(user_id=1,username="local",hashed_password="fixture"));db.commit()
        assert insert(1,"existing product")["accepted"]
    elif phase=="write":
        rows=[]
        for number,(kind,length) in enumerate(size_cases,2):
            name=value(kind,length)
            rows.append(dict(number=number,kind=kind,characters=len(name),bytes=len(name.encode()),sha256=hashlib.sha256(name.encode()).hexdigest(),
                             **insert(number,name)))
        duplicate=insert(50,value("ascii",255))
        assert not duplicate["accepted"]
        journal.write_text(json.dumps(dict(rows=rows,duplicate=duplicate),ensure_ascii=False,indent=2))
    elif phase=="read":
        records=json.loads(journal.read_text());retained=[]
        for entry in records["rows"]:
            items,_=asyncio.run(product_db.get_db_product_info(1,product_id=entry["number"]))
            if entry["accepted"]:
                assert len(items)==1 and items[0].amount==9 and items[0].selling_price==12.5
                assert hashlib.sha256(items[0].product_name.encode()).hexdigest()==entry["sha256"]
                retained.append(entry["number"])
            else:assert not items
        seed,count=asyncio.run(product_db.get_db_product_info(1,product_id=1))
        assert seed[0].product_name=="existing product" and count==1+len(retained)
        assert not asyncio.run(product_db.get_db_product_info(1,product_id=50))[0]
        (folder/(label+"-cold.json")).write_text(json.dumps(dict(retained=retained,count=count,seed_preserved=True)))
    else:raise ValueError(phase)
    engine.dispose()
if __name__=="__main__":main(*sys.argv[1:])
