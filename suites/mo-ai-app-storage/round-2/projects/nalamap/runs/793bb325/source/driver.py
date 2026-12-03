from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m.TagVectorStore(local)
        def vec(t):return [(b-127)/128 for b in hashlib.sha256(t.encode()).digest()[:16]]
        class Encoder:
            def embed_query(self,t):return vec(t)
            def embed_documents(self,ts):return [vec(t) for t in ts]
        self.s._embeddings=Encoder()
        self.f=m._tag_to_text
        self.s._get_connection()
    def write(self,k,v):
        tag={'key':'amenity','value':k,'description':v,'count_all':150,'count_ways':45}
        assert self.s.store_tags([tag])==1
        return [k,self.f(tag)]
    def read(self,h):
        k,text=h
        r,=self.s.similarity_search(text,k=1,min_count=100)
        assert r['tag']=='amenity='+k and r['score']>.999 and r['count_ways']==45
        return r['description']
