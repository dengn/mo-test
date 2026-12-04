from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m
        m.DB_PATH=Path(local)
        m.init_db()
    def write(self,k,v):
        h=self.s.create_chat(k)['id']
        self.s.add_message(h,'assistant',v,[{'uri':'fixture'}])
        return h
    def read(self,h):
        r,=self.s.get_messages(h)
        assert r['role']=='assistant' and r['sources']==[{'uri':'fixture'}]
        return r['content']
