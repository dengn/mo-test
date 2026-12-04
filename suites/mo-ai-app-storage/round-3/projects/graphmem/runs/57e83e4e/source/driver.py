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
    def write(self,k,v):
        self.s.put_many({k:vector(v)})
        return k
    def read(self,h):
        rows=self.s.get_many([h,'absent'])
        assert list(rows)==[h]
        return fingerprint(rows[h])
    def expected(self,k,v):
        import numpy as np
        arr=np.asarray(vector(v),dtype=np.float32)
        return fingerprint(arr/float(np.linalg.norm(arr)))
