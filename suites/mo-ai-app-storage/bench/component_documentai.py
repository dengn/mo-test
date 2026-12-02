import contextlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy.engine import make_url

REFERENCE_BACKEND="postgres"

async def exercise(url,out,kind):
    """document.ai query and upload rate limiting with per-user windows, retry-after, expiry and restored counters, compared with PostgreSQL's original atomic RETURNING path."""
    root=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root/"sources/documentai"))
    import psycopg
    from eaer.api.ratelimit import hit
    from eaer.api.matrixone_counter import counter_engine
    from psycopg.rows import dict_row
    os.environ["XDG_RUNTIME_DIR"]=str(out)
    from pgserver import get_server
    uri=make_url(url)
    key="EAER_MATRIXONE_RATE_LIMIT_URL"
    with contextlib.ExitStack() as stack:
        if kind=="postgres":
            os.environ.pop(key,None)
            pg=get_server(out/"pg-ref",cleanup_mode="stop")
            stack.callback(pg.cleanup)
            def open_ref():return psycopg.connect(pg.get_uri(),row_factory=dict_row,autocommit=True)
            conn=open_ref()
            stack.callback(conn.close)
            migration=root/"sources/documentai/eaer/db/migrations/versions/0010_rate_limit.py"
            import ast
            tree=ast.parse(migration.read_text())
            ddl=next(n.value for n in ast.walk(tree) if isinstance(n,ast.Constant) and isinstance(n.value,str) and "CREATE TABLE rate_limit_counter" in n.value)
            conn.execute(ddl)
        else:
            native=uri.set(drivername="mysql+pymysql").render_as_string(hide_password=False)
            os.environ[key]=native
            conn=None
        start=datetime(2026,11,1,3,12,15,tzinfo=timezone.utc)
        def check(user,action,time=start):return hit(conn,user,action,2,time)
        results=[check("a:u","query"),check("a:u","query"),check("a:u","query"),check("a:u","upload"),check("b:u","query")]
        assert results==[None,None,45,None,None]
        if kind=="postgres":
            conn.close()
            conn=open_ref()
            stack.callback(conn.close)
        else:
            counter_engine(native).dispose()
            counter_engine.cache_clear()
        results.extend([check("a:u","query",start+timedelta(seconds=5)),check("a:u","query",start+timedelta(minutes=65))])
        assert results[-2:]==[40,None]
        if kind=="postgres":
            rows=conn.execute("SELECT subject,kind,count FROM rate_limit_counter ORDER BY subject,kind").fetchall()
            values=[[r["subject"],r["kind"],r["count"]] for r in rows]
        else:
            with counter_engine(native).connect() as db:
                values=[list(row) for row in db.exec_driver_sql("SELECT subject,kind,count FROM rate_limit_counter ORDER BY subject,kind")]
            counter_engine(native).dispose()
        assert values==[["a:u","query",1],["b:u","query",1]],values
        return dict(outcomes=results,counters=values)
