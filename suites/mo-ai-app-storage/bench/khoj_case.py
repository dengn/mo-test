import json,os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"sources/khoj/src"))
from django.conf import settings
from khoj.database.matrixone_locks import process_lock_database
native=os.getenv("APP_MATRIXONE_URL")
databases={"default":json.loads(os.environ["APP_REFERENCE_DB"])} if not native else {"default":{"ENGINE":"django.db.backends.sqlite3","NAME":":memory:"},"process_locks":process_lock_database(native)}
settings.configure(DATABASES=databases,DATABASE_ROUTERS=["khoj.database.matrixone_locks.ProcessLockRouter"] if native else [],INSTALLED_APPS=["django.contrib.auth","django.contrib.contenttypes","khoj.database"],AUTH_USER_MODEL="database.KhojUser",SECRET_KEY="local",USE_TZ=True)
import django
django.setup()
from django.db import connections
from khoj.database.process_locks import ProcessLockAdapters as Locks
from khoj.database.models import ProcessLock
index=ProcessLock.Operation.INDEX_CONTENT
scheduled=ProcessLock.Operation.SCHEDULED_JOB
def run(phase):
    if phase=="warm":
        with connections[ProcessLock.objects.db].schema_editor() as e:e.create_model(ProcessLock)
        Locks.set_process_lock(index,3600)
        Locks.set_process_lock(scheduled,-1)
        assert Locks.is_process_locked_by_name(index)
    else:
        assert Locks.is_process_locked_by_name(index)
        assert not Locks.is_process_locked_by_name(scheduled) and Locks.get_process_lock(scheduled) is None
        seen=[]
        Locks.run_with_lock(lambda:seen.append("duplicate"),index)
        Locks.remove_process_lock(Locks.get_process_lock(index))
        Locks.run_with_lock(lambda:seen.append("执行索引"),index)
        assert seen==["执行索引"] and not Locks.is_process_locked_by_name(index)
        Locks.set_process_lock(ProcessLock.Operation.SCHEDULE_LEADER,3600)
        assert Locks.is_process_locked_by_name(ProcessLock.Operation.SCHEDULE_LEADER)
        Path(os.environ["APP_RECEIPT"]).write_text(json.dumps([seen,True],ensure_ascii=False))

if __name__=="__main__":run(sys.argv[1])
