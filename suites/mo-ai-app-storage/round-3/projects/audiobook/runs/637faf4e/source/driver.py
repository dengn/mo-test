from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.LLMCache(Path(local))
        self.query=lambda h:dict(roster={'A':['Speaker']},left='a',mid=h,right='b',span_type='dialog',model='fixture')
    def write(self,k,v):
        self.s.set({'role':'A','line':v},**self.query(k))
        return k
    def read(self,h):
        r=self.s.get(**self.query(h))
        assert r['role']=='A'
        return r['line']
