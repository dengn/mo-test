from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m.ChatDatabase(local)
    def write(self,k,v):
        self.s.add_message(k,'user',v)
        return k
    def read(self,h):
        row,=self.s.get_session_history(h)
        assert row['role']=='user' and row['session_id']==h
        return row['content']
