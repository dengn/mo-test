from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.VectorStore(str(Path(local).parent),'notes')
    def write(self,k,v):
        return [k,self.s.add(k,v,[1.,0.],{'page':3})]
    def read(self,h):
        k,i=h
        r=self.s.get(i)
        assert r['source_text']==k and json.loads(r['embedding'])==[1.,0.] and json.loads(r['metadata'])=={'page':3}
        return r['translated_text']
