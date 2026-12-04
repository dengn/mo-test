from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.BoundedCache(16384,namespace='local',persistent_path=Path(local))
    def write(self,k,v):
        self.s.put(k,v)
        return k
    def read(self,h):
        return self.s.get(h)
