from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.SQLiteConversationStore(local)
        self.lock=threading.Lock()
    def write(self,k,v):
        with self.lock:self.s.add_message(k,k,'assistant',v,{'page':2})
        return k
    def read(self,h):
        with self.lock:r,=self.s.get_messages(h,h)
        assert r['role']=='assistant' and r['metadata']=={'page':2}
        return r['content']
