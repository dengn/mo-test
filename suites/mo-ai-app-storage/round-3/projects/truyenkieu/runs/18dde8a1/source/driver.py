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
        self.s=m.QueryEmbeddingCache(Path(local))
        self.key=m.embedding_cache_key
    def write(self,k,v):
        vec=vector(v)
        h=self.key('fixture','query',len(vec),k)
        self.s.put(h,vec)
        return [h,len(vec)]
    def read(self,h):
        key,dim=h
        assert self.s.get(key,dim+1) is None
        return fingerprint(self.s.get(key,dim))
    def expected(self,k,v):
        return fingerprint(vector(v))
