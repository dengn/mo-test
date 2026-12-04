from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.ChatStore(local)
    def write(self,k,v):
        h=self.s.create_chat(k)
        self.s.add_message(h,'user',v)
        return h
    def read(self,h):
        r,=self.s.get_messages(h)
        assert r['role']=='user'
        return r['content']
