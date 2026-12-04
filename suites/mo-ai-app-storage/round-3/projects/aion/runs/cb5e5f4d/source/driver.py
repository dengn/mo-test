from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.ConversationStore(local)
    def write(self,k,v):
        self.s.save_user_message(k,'question',title='fixture')
        self.s.save_assistant_message(k,v,task_id=k)
        return k
    def read(self,h):
        a,b=self.s.get_messages(h)
        assert a.role=='user' and a.content=='question' and b.role=='assistant' and b.task_id==h
        return b.content
