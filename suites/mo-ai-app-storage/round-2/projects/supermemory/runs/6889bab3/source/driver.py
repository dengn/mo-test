from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m.SqliteDeriveCache(local)
        self.key=lambda k,model:m.CacheKey(hashlib.sha256(k.encode()).hexdigest(),'summary','1',model,'params')
    def write(self,k,v):
        self.s.put(self.key(k,'a'),v.encode(),kind='text')
        return k
    def read(self,h):
        assert self.s.get(self.key(h,'b')) is None
        return self.s.get(self.key(h,'a')).decode()
