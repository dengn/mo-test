from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        from langchain_core.messages import HumanMessage
        self.message=HumanMessage
        self.cls=m.SQLAlchemyChatMessageHistory
        self.url='sqlite:///'+local if kind=='reference' else os.environ['X50_URL']
    def write(self,k,v):
        s=self.cls(k,self.url)
        try:s.add_message(self.message(content=v,additional_kwargs={'source':'doc'}))
        finally:s.engine.dispose()
        return k
    def read(self,h):
        s=self.cls(h,self.url)
        try:msg,=s.messages
        finally:s.engine.dispose()
        assert msg.additional_kwargs=={'source':'doc'} and msg.type=='human'
        return msg.content
