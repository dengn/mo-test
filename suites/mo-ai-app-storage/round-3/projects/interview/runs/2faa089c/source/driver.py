from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.LLMCache(Path(local))
        self.mk=m.make_key
    def write(self,k,v):
        h=self.mk('fixture',k)
        self.s.set('rubric',h,{'score':4,'reason':v})
        return h
    def read(self,h):
        assert self.s.get('other',h) is None
        r=self.s.get('rubric',h)
        assert r['score']==4
        return r['reason']
