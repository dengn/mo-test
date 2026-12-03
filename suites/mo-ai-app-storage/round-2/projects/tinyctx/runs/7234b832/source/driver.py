from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m.ToolVectorStore(Path(local))
        self.lock=threading.Lock()
        self.digest=m.content_hash
        if not self.s.known_names():
            for n in range(4):
                word='background'+chr(97+n)
                self.s.upsert(word,word,self.digest(word),'fixture-model',None)
            self.s.commit()
    def write(self,k,v):
        term=''.join(chr(97+b%26) for b in hashlib.sha256(k.encode()).digest()[:22])
        digest=self.digest(v)
        with self.lock:
            self.s.upsert(k,term+' '+v,digest,'fixture-model',[1.,0.])
            self.s.commit()
        return [k,digest,term]
    def read(self,h):
        k,digest,term=h
        with self.lock:
            assert not self.s.is_dirty(k,digest,'fixture-model') and self.s.is_dirty(k,'new','fixture-model')
            result=self.s.bm25_search(term,3)
            name,score=result[0]
        assert len(result)==1 and name==k and score>0,(k,result)
        return name
    def expected(self,k,v):return k
