from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        from langchain_core.messages import HumanMessage
        self.message=HumanMessage
        self.s=m.ChatHistoryManager(local)
        self.s.get_messages('schema-bootstrap')
    def write(self,k,v):
        self.s.add_message(k,self.message(content=v))
        return k
    def read(self,h):
        msg,=self.s.get_messages(h)
        assert msg.type=='human'
        return msg.content
