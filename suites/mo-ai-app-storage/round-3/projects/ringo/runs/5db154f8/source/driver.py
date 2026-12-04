from pathlib import Path
import os, threading, json, hashlib

def prepare(local,kind):
    os.environ['CONVERSATIONS_DB_PATH']=local

class App:
    def __init__(self,m,local,kind):
        self.m=m
        self.m.get_messages('bootstrap')
    def write(self,k,v):
        self.m.append_messages(k,[('user','question'),('assistant',v)])
        return k
    def read(self,h):
        a,b=self.m.get_messages(h)
        assert a['content']=='question' and a['role']=='user' and b['role']=='assistant'
        return b['content']
