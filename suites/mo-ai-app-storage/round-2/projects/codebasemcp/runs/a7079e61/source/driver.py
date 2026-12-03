from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        import numpy as np
        self.np=np
        self.s=m.VectorStore(Path(local).parent)
        self.chunk=m.ChunkData
        self.lock=threading.Lock()
        def vec(k):
            seed=int.from_bytes(hashlib.sha256(k.encode()).digest()[:8],'little')
            return np.random.default_rng(seed).normal(size=384).astype(np.float32)
        self.vec=vec
        m.faiss.omp_set_num_threads(1)
    def write(self,k,v):
        chunk=self.chunk(chunk_id=k,file_path=k+'.py',chunk_type='function',symbol_name='fixture',line_start=3,line_end=5,content=v,docstring=v,signature='def fixture():',file_hash=hashlib.sha1(v.encode()).hexdigest())
        with self.lock:self.s.add_chunks([chunk],self.vec(k).reshape(1,-1))
        return k
    def read(self,h):
        with self.lock:r,=self.s.search(self.vec(h),top_k=1)
        assert r.chunk_id==h and r.file_path==h+'.py' and r.line_start==3 and r.line_end==5 and r.relevance_score>.999
        return r.docstring
