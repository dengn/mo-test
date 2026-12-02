import json
import sys
from pathlib import Path
from sqlalchemy.engine import make_url

async def exercise(url, out, kind):
    """DB-GPT's ChatHistoryDao persists and updates conversations, filters the recent list by user and system, deletes a conversation and reads it all back after a new connection manager."""
    root=Path(__file__).resolve().parents[1]
    for lib in ("dbgpt-core","dbgpt-ext"):
        sys.path.insert(0,str(root/"sources/dbgpt/packages"/lib/"src"))
    from dbgpt.storage.chat_history import ChatHistoryDao,ChatHistoryEntity,ChatHistoryMessageEntity
    from dbgpt.storage.metadata import DatabaseManager
    db=make_url(url)
    if kind=="sqlite":
        end=db.set(drivername="sqlite")
    else:
        from dbgpt_ext.datasource.rdbms.conn_matrixone import MatrixOneParameters
        params=MatrixOneParameters(host=db.host,port=db.port,user=db.username,password=db.password,database=db.database)
        end=params.db_url(charset="utf8mb4")
    def opened():
        database=DatabaseManager()
        database.init_db(end)
        return database,ChatHistoryDao(database)
    manager,repo=opened()
    for table in (ChatHistoryEntity,ChatHistoryMessageEntity):
        table.__table__.create(manager.engine)
    for i,(user,system) in enumerate([("alice","legal"),("alice","finance"),("bob","legal"),("alice","legal")]):
        assert repo.raw_update(ChatHistoryEntity(conv_uid=f"c{i}",chat_mode="chat_normal",summary=f"项目{i}",user_name=user,sys_code=system,messages="[]"))
    assert repo.update_message_by_uid(json.dumps(["新消息"],ensure_ascii=False),"c0")==1
    repo.raw_delete("c3")
    manager.engine.dispose()
    manager,repo=opened()
    try:
        uid=[row.conv_uid for row in repo.list_last_20(user_name="alice",sys_code="legal")]
        assert uid==["c0"]
        record=repo.get_by_uid("c0")
        assert json.loads(record.messages)==["新消息"] and repo.get_by_uid("c3") is None
        all_ids=[row.conv_uid for row in repo.list_last_20()]
        assert all_ids==["c2","c1","c0"]
        return dict(uid=uid,summary=record.summary,messages=json.loads(record.messages),all_ids=all_ids)
    finally:
        manager.engine.dispose()
