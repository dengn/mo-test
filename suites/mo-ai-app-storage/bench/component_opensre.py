import contextlib,os,sys
from pathlib import Path
from urllib.parse import quote
from sqlalchemy.engine import make_url
REFERENCE_BACKEND="postgres"

async def exercise(url,out,kind):
    """OpenSRE's gateway event repository claims, releases and confirms local fixture event IDs. A second client checks that retries of committed events are refused after the connection closes, compared to PostgreSQL."""
    root=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root/"sources/opensre"))
    import types
    key="gateway.core.storage"
    if key not in sys.modules:
        pkg=types.ModuleType(key)
        pkg.__path__=[str(root/"sources/opensre/gateway/core/storage")]
        sys.modules[key]=pkg
    from gateway.core.storage.events.repository import handled_slack_event_repository
    from gateway.core.storage.migrations import apply_migrations
    from gateway.core.storage.postgres import PostgresDatabase
    with contextlib.ExitStack() as stack:
        key="OPENSRE_MATRIXONE_HANDLED_EVENTS_URL"
        if kind=="postgres":
            os.environ.pop(key,None)
            os.environ["XDG_RUNTIME_DIR"]=str(out)
            from pgserver import get_server
            server=get_server(out/"pg-ref",cleanup_mode="stop")
            stack.callback(server.cleanup)
            info=server.get_postmaster_info()
            dsn="postgresql://postgres@localhost/postgres?host="+quote(str(info.socket_dir),safe="")
            def open_ref():
                database=PostgresDatabase(dsn)
                apply_migrations(database)
                return database
            db=open_ref()
        else:
            os.environ[key]=make_url(url).set(drivername="matrixone").render_as_string(hide_password=False)
            db=None
        repo=handled_slack_event_repository(db)
        result=[repo.claim("evt-a"),repo.claim("evt-a"),repo.release("evt-a"),repo.claim("evt-a"),repo.confirm("evt-a"),repo.claim("evt-b"),repo.release("evt-b")]
        assert result==[True,False,True,True,True,True,True],result
        if db:
            db._get_pool().closeall()
            db=open_ref()
            stack.callback(db._get_pool().closeall)
        cold=handled_slack_event_repository(db)
        result += [cold.claim("evt-a"),cold.release("evt-a"),cold.claim("evt-a"),cold.claim("evt-b"),cold.confirm("evt-b")]
        assert result[-5:]==[False,True,False,True,True],result
        return result
