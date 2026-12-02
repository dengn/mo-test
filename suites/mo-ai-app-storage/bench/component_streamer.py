import importlib
import os
from sqlalchemy.engine import make_url
async def exercise(url,out,kind):
    """Streamer Sales application product create, update, per-owner listing, paging and soft deletion."""
    uri=make_url(url).set(drivername="sqlite" if kind=="sqlite" else "matrixone+pymysql")
    os.environ['STREAMER_DATABASE_URL']=uri.render_as_string(hide_password=False)
    from server.base.models.user_model import UserInfo
    from server.base.models.product_model import ProductInfo
    from server.base.models import streamer_info_model,streamer_room_model
    from server.base.database import init_db,product_db
    from sqlmodel import Session
    def reload_db():
        init_db.DB_ENGINE.dispose();importlib.reload(init_db);return importlib.reload(product_db)
    api=reload_db();engine=init_db.DB_ENGINE
    for table in (UserInfo.__table__,ProductInfo.__table__):table.create(engine)
    with Session(engine) as session:
        u=UserInfo(username="user",hashed_password="fixture")
        session.add(u);session.commit();uid=u.user_id
    def product(i,price):
        return ProductInfo(product_name=f"商品{i}",product_class="茶",heighlights="清香",image_path=f"/img{i}",instruction="/tea",
                           departure_place="杭州",delivery_company="速递",selling_price=price,amount=i+2,user_id=uid)
    for i in range(4):assert api.create_or_update_db_product_by_id(0,product(i,12.5),uid)
    rows,count=await api.get_db_product_info(uid)
    assert count==4 and len(rows)==4
    pid=rows[1].product_id
    api.create_or_update_db_product_by_id(pid,product(1,19.75),uid)
    assert await api.delete_product_id(rows[-1].product_id,uid)
    api=reload_db()
    rows,count=await api.get_db_product_info(uid)
    assert count==3 and [(r.product_name,r.selling_price) for r in rows]==[("商品0",12.5),("商品1",19.75),("商品2",12.5)]
    page,_=await api.get_db_product_info(uid,current_page=2,page_size=1)
    assert [r.product_name for r in page]==["商品1"]
    other,_=await api.get_db_product_info(uid+1);assert other==[]
    return [(r.product_name,r.selling_price,r.amount) for r in rows]
