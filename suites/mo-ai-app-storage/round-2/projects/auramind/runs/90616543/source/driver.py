from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m.Database(local)
    def write(self,k,v):
        h=int.from_bytes(hashlib.sha256(k.encode()).digest()[:7],'big')+1
        self.s.add_user(h,k,'test','case')
        self.s.add_message(h,v,True)
        return h
    def read(self,h):
        row,=self.s.get_chat_history(h)
        assert row[1]==1
        return row[0]
