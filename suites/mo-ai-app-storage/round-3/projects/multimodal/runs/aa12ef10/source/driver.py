from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.ConversationStore(local)
    def write(self,k,v):
        s=self.s.create_session(k)
        i=self.s.add_message(s.id,'user',v,[{'name':'test.png'}])
        return [s.id,i]
    def read(self,h):
        sid,i=h
        r=self.s.get_message(i)
        assert r.session_id==sid and r.role=='user' and json.loads(r.attachments)==[{'name':'test.png'}]
        return r.content
