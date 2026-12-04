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
    def write(self,k,v):
        vec=vector(v)
        self.s.put(k,'fixture',struct.pack('<'+'f'*len(vec),*vec))
        return k
    def read(self,h):
        return hashlib.sha256(self.s.get(h)).hexdigest()
    def expected(self,k,v):
        return fingerprint(vector(v))
