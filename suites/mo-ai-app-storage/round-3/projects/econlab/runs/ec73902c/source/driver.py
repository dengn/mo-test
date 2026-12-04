from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.DocumentStore(str(Path(local).parent))
        self.doc=m.Document
        self.lock=threading.Lock()
    def write(self,k,v):
        d=self.doc(doc_id=k,title=k,abstract=v,authors=['fixture'],year=2024,source='catalog')
        with self.lock:assert self.s.add_documents([d],compute_embeddings=False)==1
        return k
    def read(self,h):
        with self.lock:r=self.s.get_by_id(h)
        assert r.title==h and r.authors==['fixture'] and r.year==2024 and r.source=='catalog'
        return r.abstract
