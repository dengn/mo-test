from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m
        m._DB_PATH=Path(local)
        self.params=lambda h:{'model':'local','messages':[{'role':'user','content':h}]}
    def write(self,k,v):
        self.s.set_chat_cached('provider',self.params(k),v,{'total_tokens':9})
        return k
    def read(self,h):
        r,usage=self.s.get_chat_cached('provider',self.params(h))
        assert usage['total_tokens']==9
        return r
