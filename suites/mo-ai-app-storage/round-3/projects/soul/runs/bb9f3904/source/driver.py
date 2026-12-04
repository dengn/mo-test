from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.MemoryStore(local)
        self.lock=threading.Lock()
    def write(self,k,v):
        with self.lock:i=self.s.add_memory(v,'long_term',{'source':k})
        return [i,k]
    def read(self,h):
        i,k=h
        with self.lock:r=self.s.get_memory(i)
        assert r.memory_type=='long_term' and r.metadata=={'source':k}
        return r.content
