from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m
        m.DB_PATH=Path(local)
        m.init_db()
    def write(self,k,v):
        h=self.s.create_chat(k,'tenant','fixture')['id']
        self.s.add_message(h,'assistant',v,'review')
        return [h,k]
    def read(self,h):
        h,k=h
        a,=self.s.get_messages(h,k)
        assert a['role']=='assistant' and a['node']=='review'
        return a['content']
