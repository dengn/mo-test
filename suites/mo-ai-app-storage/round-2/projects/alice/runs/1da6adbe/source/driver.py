from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m.Database(local)
    def write(self,k,v):
        h=self.s.create_session(k,'fixture','small')
        self.s.add_message(h,'assistant',v,[{'name':'lookup','arguments':{'n':3}}])
        return h
    def read(self,h):
        row,=self.s.get_messages(h)
        assert row['tool_calls']==[{'name':'lookup','arguments':{'n':3}}] and row['role']=='assistant'
        return row['content']
