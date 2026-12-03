from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.m=m
        self.file=local
        m.connect(local).close()
        self.get=lambda:m.connect(local,readonly=True)
    def write(self,k,v):
        from contextlib import closing
        row={'serial':k,'day':'20261004','time':'011203','title':v,'provider':'fixture','tags':[(k,'alpha'),(k+'b','beta')]}
        with closing(self.m.connect(self.file)) as c:assert self.m.upsert(c,[row])==1
        return k
    def read(self,h):
        from contextlib import closing
        with closing(self.get()) as c:
            row,=self.m.search(c,ticker=h,all_keywords=['茶'],since='2026-10-03',until='2026-10-05')
        assert row['serial']==h and row['provider']=='fixture' and row['tag_names']=='alpha,beta'
        return row['title']
