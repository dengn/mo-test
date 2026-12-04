from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.ConversationStore(Path(local))
    def write(self,k,v):
        h=self.s.create(k)
        self.s.add(h,'user','question')
        self.s.add(h,'assistant',v)
        return h
    def read(self,h):
        a,b=self.s.load(h)
        assert a=={'role':'user','content':'question'} and b['role']=='assistant'
        return b['content']
