from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.m=m
        m.VECTOR_DB=Path(local)
    def write(self,k,v):
        digest=hashlib.sha256(k.encode()).hexdigest()[:32]
        self.m.save_vector('local',k,1,digest,[.75,.25],None)
        self.m.save_vector('local',k,1,digest,None,{v:.5})
        return [k,digest]
    def read(self,h):
        dense,sparse=self.m.load_vector('local',h[0],1,h[1])
        assert dense==[.75,.25] and len(sparse)==1
        word,value=next(iter(sparse.items()))
        assert value==.5
        return word
