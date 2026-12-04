from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        m.DB_PATH=Path(local)
        m.init_db()
        self.s=m.ChatStore
    def write(self,k,v):
        h=self.s.create_session(k)['id']
        self.s.add_message(h,'assistant',v)
        return h
    def read(self,h):
        r,=self.s.get_messages(h)
        assert r['role']=='assistant'
        return r['content']
