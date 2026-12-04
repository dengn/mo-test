from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.DocumentStore(Path(local))
    def write(self,k,v):
        d=self.s.create_document(k,k,len(v.encode()),None)
        i,=self.s.add_chunks(d,[{'chunk_index':0,'text':v,'page_start':2,'page_end':3,'page_spans':[]}])
        return [i,d,k]
    def read(self,h):
        i,d,k=h
        r=self.s.get_chunks([i])[i]
        assert r['document_id']==d and r['filename']==k and r['page_start']==2 and r['page_end']==3
        return r['text']
