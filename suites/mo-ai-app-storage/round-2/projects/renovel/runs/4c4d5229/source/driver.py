from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        import numpy as np
        self.s=m.VectorStore(Path(local))
        self.vectors=np.eye(2,dtype=np.float32)
    def write(self,k,v):
        self.s.replace_chapter(k,'chapter',[v,'distractor'],'fixture',self.vectors)
        return k
    def read(self,h):
        texts=self.s.chapter_texts(h,'chapter')
        assert len(texts)==2 and texts[1]=='distractor'
        matches=self.s.search(h,'fixture',self.vectors[0],2,{'chapter'})
        assert matches==texts
        return matches[0]
