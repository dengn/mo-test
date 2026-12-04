from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.MemoryStore(local)
    def write(self,k,v):
        self.s.save_bio('server',k,'reader',v)
        return k
    def read(self,h):
        r=self.s.get_user_bio('server',h)
        assert self.s.get_user_bio('other',h) is None and r.user_name=='reader'
        return r.bio
