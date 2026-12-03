from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        import sys
        self.m=m
        if kind=='reference':
            sys.path.append('/workspace/mo-ai-dec/current-batch/pgref-venv/lib/python3.12/site-packages')
            import tempfile
            runtime=Path(os.environ['X50_ROOT'])/'results/pg-runtime'
            runtime.mkdir(mode=0o700,exist_ok=True)
            os.environ['XDG_RUNTIME_DIR']=str(runtime)
            import pgserver,psycopg
            self.pg=pgserver.get_server(Path(local).parent/'pg',cleanup_mode='delete')
            self.get=lambda:psycopg.connect(self.pg.get_uri(),autocommit=True)
        else:
            from mo_dbapi import connect
            self.get=lambda:connect(local)
        from contextlib import contextmanager
        @contextmanager
        def transaction():
            conn=self.get()
            try:
                yield conn
                conn.commit()
            finally:conn.close()
        self.transaction=transaction
        with transaction() as conn:m.ensure_conversations_table(conn)
    def write(self,k,v):
        with self.transaction() as c:
            self.m.append_turn(c,k,'user',v,'owner-'+k)
            self.m.append_turn(c,k,'assistant','ack','owner-'+k)
        return k
    def read(self,h):
        with self.transaction() as c:
            history=self.m.get_history(c,h)
            assert self.m.get_recent_window(c,h)==history and self.m.get_owner(c,h)=='owner-'+h
        assert len(history)==2 and history[0]['role']=='user' and history[1]=={'role':'assistant','content':'ack'}
        return history[0]['content']
