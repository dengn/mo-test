from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.ChatStore(Path(local))
        self.lock=threading.Lock()
    def write(self,k,v):
        with self.lock:
            t=self.s.create_thread(persona_id='fixture',title=k)
            self.s.add_message(thread_id=t.id,role='assistant',content=v,meta={'step':1})
        return t.id
    def read(self,h):
        with self.lock:r,=self.s.list_messages(h)
        assert r.role=='assistant' and r.meta=={'step':1}
        return r.content
