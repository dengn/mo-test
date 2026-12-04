from pathlib import Path
import os, threading, json, hashlib

def prepare(local,kind):
    os.environ['TERM_SESSION_ID']=local

class App:
    def __init__(self,m,local,kind):
        from langchain_core.messages import AIMessage
        self.msg=AIMessage
        self.history=m.load_history
        s=self.history('schema-bootstrap')
        s.engine.dispose()
    def write(self,k,v):
        s=self.history(k)
        try:s.add_message(self.msg(content=v))
        finally:s.engine.dispose()
        return k
    def read(self,h):
        s=self.history(h)
        try:row,=s.messages
        finally:s.engine.dispose()
        assert row.type=='ai'
        return row.content
