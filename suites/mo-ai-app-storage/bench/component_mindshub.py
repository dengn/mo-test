import importlib
import os
import sys
import types
from pathlib import Path
from sqlalchemy.engine import make_url

async def exercise(url,out,kind):
    """MindsHub's MIT-licensed pinned Anton agent dispatch store persists separate inboxes and outboxes, acknowledges message delivery and verifies undelivered rows across two sessions after reopening."""
    root=Path(__file__).resolve().parents[1]
    sub=root/"sources/mindshub/backend/core_agent"
    sys.path.insert(0,str(sub))
    package="anton.core.dispatch"
    if package not in sys.modules:
        namespace=types.ModuleType(package)
        namespace.__path__=[str(sub/"anton/core/dispatch")]
        sys.modules[package]=namespace
    source=importlib.import_module(package+".session_store")
    env="ANTON_MATRIXONE_SESSION_URL"
    if kind=="matrixone":os.environ[env]=make_url(url).set(drivername="mysql+pymysql").render_as_string(hide_password=False)
    else:os.environ.pop(env,None)
    paths=[out/"group"/name for name in ("session-a","session-b")]
    def opened():return [source.open_store(path) for path in paths]
    a,b=opened()
    first=a.append("in","chat",{"q":"甲"})
    a.append("in","webhook",{"count":7})
    reply=a.append("out","reply",{"a":"乙"})
    b.append("in","chat",{"q":"另一会话"})
    a.mark_delivered(first,"in")
    assert [r.kind for r in a.read_undelivered("in")]==["webhook"]
    assert [r.kind for r in a.read_undelivered("out")]==["reply"]
    a.mark_delivered(reply,"out")
    a.close();b.close()
    a,b=opened()
    try:
        result=[[[r.direction,r.kind,r.content,r.delivered] for r in store.read_undelivered(direction)] for store,direction in [(a,"in"),(a,"out"),(b,"in"),(b,"out")]]
        assert result==[[["in","webhook",{"count":7},False]],[],[["in","chat",{"q":"另一会话"},False]],[]]
        return result
    finally:
        a.close();b.close()
