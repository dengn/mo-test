from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.LLMCache(local)
        self.key=lambda k:m.request_key('local',17,'fixture',k)
    def write(self,k,v):
        self.s.put(self.key(k),v)
        return k
    def read(self,h):
        return self.s.get(self.key(h))
