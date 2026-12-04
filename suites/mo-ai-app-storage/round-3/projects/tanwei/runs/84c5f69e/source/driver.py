from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.ConversationStore(local)
        self.s.initialize()
    def write(self,k,v):
        self.s.append(k,role='user',content='question')
        self.s.append(k,role='assistant',content=v)
        return k
    def read(self,h):
        a,b=self.s.load(h)
        assert a=={'role':'user','content':'question'} and b['role']=='assistant'
        return b['content']
