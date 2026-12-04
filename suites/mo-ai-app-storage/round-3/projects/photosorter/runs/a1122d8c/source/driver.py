from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.ArtifactCache(Path(local))
    def write(self,k,v):
        self.s.put('vision',k,{'caption':v,'labels':['event']})
        return k
    def read(self,h):
        assert self.s.get('other',h) is None
        r=self.s.get('vision',h)
        assert r['labels']==['event']
        return r['caption']
