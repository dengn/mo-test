from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.LLMResponseCache(Path(local))
        self.lock=threading.Lock()
    def write(self,k,v):
        with self.lock:self.s.put(model='fixture',prompt=k,logical_request='search',parameters={'n':1},content=v)
        return k
    def read(self,h):
        with self.lock:
            assert self.s.get_first(model='fixture',prompt=h,logical_request='search',parameters={'n':2}) is None
            return self.s.get_first(model='fixture',prompt=h,logical_request='search',parameters={'n':1})
