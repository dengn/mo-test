from pathlib import Path
import os, threading, json, hashlib

def prepare(local,kind):
    os.environ['LOCALAPPDATA']=str(Path(local).parent)

class App:
    def __init__(self,m,local,kind):
        self.s=m.ConversationStore()
    def write(self,k,v):
        i=self.s.create_conversation(k)
        self.s.add_message(i,'assistant',v)
        return i
    def read(self,h):
        r,=self.s.get_messages(h)
        assert r['role']=='assistant'
        return r['content']
