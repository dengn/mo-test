from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.SQLiteChatStore(Path(local))
        self.s.init_db()
    def write(self,k,v):
        self.s.upsert_session('owner',{'id':k,'title':k,'pipeline':'test','messages':[{'role':'assistant','content':v}]})
        return k
    def read(self,h):
        r=self.s.get_session('owner',h)
        a,=r['messages']
        assert r['title']==h and a['role']=='assistant'
        return a['text']
