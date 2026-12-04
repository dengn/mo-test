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
        import numpy as np
        self.np=np
        self.s=m.EmbeddingCache(local)
        self.lock=threading.Lock()
    def write(self,k,v):
        with self.lock:self.s.put_batch([(k,self.np.asarray(vector(v),dtype='<f4'),'fixture')])
        return k
    def read(self,h):
        with self.lock:rows=self.s.get_batch([h,'absent'])
        assert list(rows)==[h]
        return fingerprint(rows[h])
    def expected(self,k,v):
        return fingerprint(vector(v))
