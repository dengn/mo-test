from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.m=m
        self.file=local
        self.local=threading.local()
        def store():
            if not hasattr(self.local,'handle'):
                self.local.handle=m.KVStore(local).__enter__()
            return self.local.handle
        self.store=store
    def write(self,k,v):
        s=self.store()
        s.put(k,'initial')
        s.put(k,v)
        return k
    def read(self,h):
        return self.store().get(h)
