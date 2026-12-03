from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m
        m.DB_PATH=Path(local)
        m.init_db()
    def write(self,k,v):
        h=self.s.create_chat(k)['id']
        self.s.add_message(h,'assistant',v,{'test':'offline'})
        return h
    def read(self,h):
        row,=self.s.get_messages(h)
        assert row['role']=='assistant' and row['reasoning']=={'test':'offline'}
        return row['content']
