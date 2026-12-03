from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m.SQLiteManager(local)
        self.lock=threading.RLock()
    def write(self,k,v):
        with self.lock:self.s.add_history(k,'old',v,'UPDATE','2026-01-02 10:11:00','2026-01-02 10:12:00')
        return k
    def read(self,h):
        with self.lock:r,=self.s.get_history(h)
        assert r['memory_id']==h and r['event']=='UPDATE' and r['old_memory']=='old'
        return r['new_memory']
