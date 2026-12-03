from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m.SqliteVectorStore(local,dimension=2)
        self.s.connect()
        self.lock=threading.RLock()
    def write(self,k,v):
        with self.lock:
            self.s.upsert([{'memory_id':k+str(i),'user_id':k,'content':text,'vector':vec} for i,(text,vec) in enumerate(((v,[1.,0.]),('other',[0.,1.])))])
        return k
    def read(self,h):
        with self.lock:
            a,b=self.s.search([1.,0.],where="user_id = '"+h+"'",top_k=2)
        assert a['memory_id']==h+'0' and abs(a['_distance'])<1e-6 and b['content']=='other'
        return a['content']
