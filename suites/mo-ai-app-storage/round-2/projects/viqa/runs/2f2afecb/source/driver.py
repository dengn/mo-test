from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m
        m.init_db()
    def write(self,k,v):
        h=self.s.create_new_conversation()
        self.s.add_message(h,'user',v,b'vector-image')
        return h
    def read(self,h):
        row,=self.s.get_messages(h)
        assert row['role']=='user' and row['image_data']==b'vector-image'
        return row['content']
