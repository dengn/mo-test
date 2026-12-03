from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        import base64
        from cryptography.fernet import Fernet
        m.crypto._fernet=Fernet(base64.urlsafe_b64encode(hashlib.sha256(b'local synthetic fixture').digest()))
        m.DB_FILE=local
        m.init_db()
        self.s=m
    def write(self,k,v):
        self.s.set_file(k,'draft')
        self.s.set_file(k,v)
        return k
    def read(self,h):
        return self.s.get_file(h)
