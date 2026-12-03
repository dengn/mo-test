from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.uid=lambda k:int.from_bytes(hashlib.sha256(k.encode()).digest()[:6],'big')
        self.vector=lambda v:[(a-127)/128 for a in hashlib.sha256(v.encode()).digest()[:16]]
        import numpy as np,sqlite_vec
        self.np=np
        if kind=='reference':Path(local).touch()
        self.s=m.InferenceVectorStore(local,sqlite_vec.loadable_path())
        assert self.s.create_tables(16),self.s.unavailable_reason()
    def write(self,k,v):
        uid=self.uid(k)
        query=self.vector(v)
        assert self.s.add(uid,'image',self.np.array(query,dtype=self.np.float32))
        return [uid,query]
    def read(self,h):
        uid,q=h
        match,=self.s.search(q,'image',limit=1)
        assert match['score']>.99999 and match['image_id']==uid
        return str(match['image_id'])
    def expected(self,k,v):
        return str(self.uid(k))
