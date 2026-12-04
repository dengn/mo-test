from pathlib import Path
import os, threading, json, hashlib

import struct
def vector(value):
    size=max(4, len(value.encode())//4)
    raw=hashlib.shake_256(value.encode()).digest(size)
    return [(b-128)/128 for b in raw]
def fingerprint(vector_value):
    values=list(vector_value)
    return hashlib.sha256(struct.pack('<'+'f'*len(values),*values)).hexdigest()


class App:
    def __init__(self,m,local,kind):
        self.s=m.EmbeddingCache(local)
        self.lock=threading.Lock()
    def write(self,k,v):
        with self.lock:self.s.put('fixture','query',k,vector(v))
        return k
    def read(self,h):
        with self.lock:
            assert self.s.get('fixture','document',h) is None
            return fingerprint(self.s.get('fixture','query',h))
    def expected(self,k,v):
        return fingerprint(vector(v))
