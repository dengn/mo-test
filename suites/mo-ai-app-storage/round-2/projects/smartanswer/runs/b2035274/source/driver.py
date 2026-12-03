from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.store=lambda k:m.ChatMemory(None,k,connection_string='sqlite:///'+local if kind=='reference' else os.environ['X50_URL'])
    def write(self,k,v):
        s=self.store(k)
        try:
            assert s.add_question(v)==v
            s.add_answer('ack')
        finally:s.memory.chat_memory.engine.dispose()
        return k
    def read(self,h):
        s=self.store(h)
        try:a,b=s.get_chat_history()
        finally:s.memory.chat_memory.engine.dispose()
        assert a.type=='human' and b.type=='ai' and b.content=='ack'
        return a.content
