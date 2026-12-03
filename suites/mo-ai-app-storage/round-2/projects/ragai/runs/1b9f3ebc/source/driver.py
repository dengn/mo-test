from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        import numpy as np
        self.vec=np.eye(2,dtype=np.float32)
        self.s=m.VectorStore(local)
    def write(self,k,v):
        uid=int.from_bytes(hashlib.sha256(k.encode()).digest()[:7],'big')
        doc=self.s.store_document(k,'guide.md',[v,'different'],self.vec,user_id=uid)
        return [uid,doc]
    def read(self,h):
        a,b=self.s.search_similar(self.vec[0],top_k=2,user_id=h[0])
        assert a['document_id']==h[1] and a['filename']=='guide.md' and a['similarity']>.99 and b['similarity']==0 and b['content']=='different'
        return a['content']
