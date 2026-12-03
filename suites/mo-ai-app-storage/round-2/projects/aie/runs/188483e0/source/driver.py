from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        import numpy as np
        class Encoder:
            def encode(self,texts,normalize_embeddings=True):
                return np.array([[0.,1.] if t=='off-topic' else [1.,0.] for t in texts],dtype=np.float32)
        self.s=m.VectorStore(Path(local))
        self.s.embedding_model=Encoder()
    def write(self,k,v):
        h=self.s.add(v,{'topic':'guide'},source_type='knowledge',source_id=k)
        self.s.add('off-topic',{},source_type='knowledge',source_id=k)
        return [k,h]
    def read(self,h):
        r,=self.s.search('lookup',source_type='knowledge',source_id=h[0],min_score=.9)
        assert r['id']==h[1] and r['metadata']=={'topic':'guide'} and r['score']>.99
        return r['content']
