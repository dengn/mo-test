from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.uid=lambda k:int.from_bytes(hashlib.sha256(k.encode()).digest()[:6],'big')
        self.vector=lambda v:[(a-127)/128 for a in hashlib.sha256(v.encode()).digest()[:16]]
        self.s=m
        m.settings.database_url='sqlite:///'+local
        m.settings.embedding_dimensions=16
        m.ensure_vector_store()
    def write(self,k,v):
        uid=self.uid(k)
        vec=self.vector(v)
        self.s.upsert_chunk_embeddings([(uid,vec)])
        return [uid,vec]
    def read(self,h):
        uid,vec=h
        match,=self.s.search_chunk_embeddings(vec,limit=1)
        assert match[0]==uid and abs(match[1])<.00001
        return str(match[0])
    def expected(self,k,v):
        return str(self.uid(k))
