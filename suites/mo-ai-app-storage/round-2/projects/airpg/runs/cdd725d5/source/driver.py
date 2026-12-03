from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.m=m
        m.init_db()
    def write(self,k,v):
        assert self.m.add_user(k,'fixture')
        uid=self.m.get_user(k)[0]
        assert self.m.add_player(uid,'bard') and self.m.add_message(uid,v,True)
        return uid
    def read(self,h):
        assert self.m.get_player(h)=='bard'
        msg,=self.m.get_messages(h)
        assert msg['is_ai_response'] and msg['timestamp']
        return msg['content']
