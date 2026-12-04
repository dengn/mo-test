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
        self.s=m.EmbeddingCache(Path(local))
    def write(self,k,v):
        self.s.set_embedding('fixture',k,self.np.array(vector(v),dtype='<f4'))
        return k
    def read(self,h):
        assert self.s.get_embedding('other',h) is None
        return fingerprint(self.s.get_embedding('fixture',h))
    def expected(self,k,v):
        return fingerprint(vector(v))
