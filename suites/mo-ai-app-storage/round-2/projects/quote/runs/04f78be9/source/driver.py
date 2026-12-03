from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m.SalesDatabase(local)
    def write(self,k,v):
        h=self.s.get_or_create_conversation(k)
        self.s.add_message(h,'assistant',v)
        return h
    def read(self,h):
        row,=self.s.get_conversation_messages(h)
        assert row['role']=='assistant'
        return row['content']
