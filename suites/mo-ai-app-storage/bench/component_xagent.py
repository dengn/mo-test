import os
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
async def exercise(url,out,kind):
    """XAgent server recorder operations, typed records, per-interaction isolation and fresh-engine readback."""
    uri=make_url(url).set(drivername="sqlite" if kind=="sqlite" else "matrixone+pymysql")
    os.environ["MYSQL_DB_URL"]=uri.render_as_string(hide_password=False)
    from XAgentServer.database.interface.recorder import RecordDBInterface as api
    from XAgentServer.database.models import RunningRecord
    from XAgentServer.models.recorder import XAgentRunningRecord
    engine=create_engine(uri)
    RunningRecord.__table__.create(engine)
    with Session(engine) as s:
        for i in range(5):
            r=XAgentRunningRecord(record_id="run-a",current=str(i),node_id=f"n{i}",node_type="gen",data={"answer":f"答{i} 🪶"},create_time=f"2026-01-01T00:00:0{i}",update_time=f"2026-01-01T00:00:0{i}",is_deleted=False)
            api.insert_record(s,r)
    engine.dispose();engine=create_engine(uri)
    with Session(engine) as s:
        data=sorted([(r.current,r.node_id,r.data) for r in api.get_record_list(s,"run-a")])
        assert data==[(str(i),f"n{i}",{"answer":f"答{i} 🪶"}) for i in range(5)]
        assert api.get_record_list(s,"other")==[]
    engine.dispose()
    return data
