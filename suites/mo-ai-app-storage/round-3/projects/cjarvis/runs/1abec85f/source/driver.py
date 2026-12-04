from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.ConversationStore(local)
        self.lock=threading.Lock()
    def write(self,k,v):
        with self.lock:
            h=self.s.start()
            self.s.append(h,{'role':'user','content':v})
            self.s.end(h)
        return h
    def read(self,h):
        with self.lock:r,=self.s.messages(h)
        assert r['role']=='user'
        return r['content']
