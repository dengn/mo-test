from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.MemoryStore(m.MemoryConfig(db_path=local,max_entries=50000,ttl_days=0))
    def write(self,k,v):
        i=self.s.store(v,category='insight',symbol=k,metadata={'period':'annual'})
        return [i,k]
    def read(self,h):
        i,k=h
        r,=self.s.get_by_symbol(k,'insight')
        assert r.memory_id==i and r.metadata=={'period':'annual'}
        return r.content
