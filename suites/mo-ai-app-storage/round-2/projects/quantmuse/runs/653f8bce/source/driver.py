from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        import numpy as np
        from datetime import datetime
        self.s=m.VectorStore(local)
        self.cls=m.VectorDocument
        self.vec=np.array([1.,0.,0.],dtype=np.float32)
        self.dt=datetime.fromisoformat('2025-01-02T03:04:05')
        self.lock=threading.RLock()
    def write(self,k,v):
        doc=self.cls(k,v,{'desk':'research'},self.vec,self.dt,'offline')
        with self.lock:assert self.s.add_document(doc,k)
        return k
    def read(self,h):
        with self.lock:
            doc=self.s.get_document(h)
            match,=self.s.search_similar(self.vec,collection=h,top_k=1)
        assert doc.id==h and doc.metadata=={'desk':'research'} and doc.embedding.tolist()==[1.,0.,0.]
        assert match[0].id==h and match[1]>.99
        return doc.content
