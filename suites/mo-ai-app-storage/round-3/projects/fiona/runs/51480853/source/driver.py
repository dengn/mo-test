from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.ChatStore(Path(local))
    def write(self,k,v):
        s=self.s.create_session('reader')
        self.s.add_message(s,'agent',v,personality='reader',token_count=19,model='fixture')
        return s
    def read(self,h):
        row,=self.s.get_messages(h)
        assert row.role=='agent' and row.personality=='reader' and row.token_count==19 and row.model=='fixture'
        return row.content
