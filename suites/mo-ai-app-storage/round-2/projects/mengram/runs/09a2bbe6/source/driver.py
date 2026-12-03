from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        import numpy as np
        class Encoder:
            def embed(self,t):return np.array([0.,1.] if t=='other' else [1.,0.],dtype=np.float32)
        self.local=threading.local()
        self.lock=threading.Lock()
        def get():
            if not hasattr(self.local,'s'):
                with self.lock:self.local.s=m.VectorStore(local,Encoder())
            return self.local.s
        self.get=get
    def write(self,k,v):
        s=self.get()
        s.add_chunk(k+'1',k,'note','intro',v,0)
        s.add_chunk(k+'2',k,'note','closing','other',1)
        return k
    def read(self,h):
        import numpy as np
        a,b=self.get().search_by_entity(h)
        assert (a['id'],a['section'],b['content'])==(h+'1','intro','other') and np.frombuffer(a['embedding'],np.float32).tolist()==[1.,0.]
        return a['content']
