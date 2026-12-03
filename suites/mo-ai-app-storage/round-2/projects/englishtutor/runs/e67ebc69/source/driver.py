from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.local=threading.local()
        self.lock=threading.Lock()
        if kind!='reference':m.Database().conn.close()
        def get():
            if not hasattr(self.local,'s'):
                with self.lock:self.local.s=m.Database() if kind=='reference' else m.Database(initialize=False)
            return self.local.s
        self.get=get
    def write(self,k,v):
        s=self.get()
        h=s.create_conversation('B2',k)
        s.add_message(h,v,'student')
        return h
    def read(self,h):
        row,=self.get().get_messages(h)
        assert row[1]=='student'
        self.get().conn.commit()
        return row[0]
