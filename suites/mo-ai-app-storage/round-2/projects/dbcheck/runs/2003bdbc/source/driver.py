from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m.VectorStore(local)
    def write(self,k,v):
        chunks=[{'content':text,'metadata':{'doc_id':k,'chunk_index':i,'db_type':k,'source':'unit'}} for i,text in enumerate((v,'distractor'))]
        assert len(self.s.add_documents(chunks,[[1.,0.],[0.,1.]]))==2
        return k
    def read(self,h):
        a,b=self.s.search([1.,0.],db_type=h,top_k=2)
        assert a['source']=='unit' and a['score']>.99 and b['score']<.01 and b['content']=='distractor'
        return a['content']
