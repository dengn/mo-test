from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.m=m
        self.uid=lambda k:int.from_bytes(hashlib.sha256(k.encode()).digest()[:6],'big')
        self.digest=lambda v:hashlib.sha256(v.encode()).hexdigest()
        from contextlib import contextmanager
        @contextmanager
        def conn():
            c=m.sqlite3.connect(local)
            c.row_factory=m.sqlite3.Row
            try:
                yield c
                c.commit()
            finally:c.close()
        self.conn=conn
        with conn() as c:m.DocumentChunksTable.create(c);m.DocumentMetaTable.create(c)
    def write(self,k,v):
        uid=self.uid(k)
        d=self.digest(v)
        with self.conn() as c:
            self.m.DocumentChunksTable.insert_many(c,[self.m.ChunkRow(k+'a'+d,uid),self.m.ChunkRow(k+'b'+d,uid)])
            self.m.DocumentMetaTable.upsert_many(c,[self.m.DocumentMetaRow(uid,'2026-01-02T03:04:05Z')])
        return [k,uid]
    def read(self,h):
        k,uid=h
        with self.conn() as c:
            a,b=sorted(self.m.DocumentChunksTable.chunk_ids_for_document(c,uid))
            if k.startswith('fixture_'):assert self.m.DocumentMetaTable.all_modified_times(c)[str(uid)]=='2026-01-02T03:04:05Z'
        assert a.startswith(k+'a') and b==k+'b'+a[len(k)+1:]
        return a[len(k)+1:]
    def expected(self,k,v):return self.digest(v)
