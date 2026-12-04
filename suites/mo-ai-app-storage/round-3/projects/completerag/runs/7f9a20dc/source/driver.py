from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.m=m
        m.DB_DIR=str(Path(local).parent)
        m.DB_PATH=local
        m.init_db()
    def write(self,k,v):
        self.m.upsert_conversation(k,user_query='question',route='direct')
        self.m.save_messages(k,[{'role':'user','content':'question'},{'role':'assistant','content':v}])
        return k
    def read(self,h):
        a,b=self.m.get_conversation_history(h)
        assert a['role']=='user' and a['content']=='question' and b['role']=='assistant'
        return b['content']
