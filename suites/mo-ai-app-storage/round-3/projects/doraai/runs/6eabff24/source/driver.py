from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.ConversationStore(storage_dir=Path(local).parent,db_path=local)
    def write(self,k,v):
        c=self.s.create_conversation(k)
        self.s.append_message(c.conversation_id,'assistant',v,model='fixture',sources=[{'title':'source'}])
        return c.conversation_id
    def read(self,h):
        r,=self.s.get_messages(h)
        assert r.role=='assistant' and r.model=='fixture' and r.sources[0]['title']=='source'
        return r.content
