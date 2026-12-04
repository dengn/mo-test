from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.m=m
        m.DATABASE_PATH=Path(local)
    def write(self,k,v):
        return self.m.save_conversation(None,[{'role':'user','content':k},{'role':'assistant','content':v}])
    def read(self,h):
        a,b=self.m.load_conversation(h)
        assert a['role']=='user' and b['role']=='assistant'
        return b['content']
