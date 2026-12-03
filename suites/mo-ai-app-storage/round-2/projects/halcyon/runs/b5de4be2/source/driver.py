from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m.db_manager
    def write(self,k,v):
        h=self.s.create_session(k).id
        self.s.add_message(h,'user',v)
        return h
    def read(self,h):
        row,=self.s.get_session_messages(h)
        assert row.role=='user'
        return row.content
