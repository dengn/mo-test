from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        from datetime import datetime
        self.dt=datetime.fromisoformat('2026-01-01T02:00:00')
        m.CONFIG_DIR=Path(local).parent
        self.s=m.ConversationStore(Path(local))
        self.msg=m.Message
    def write(self,k,v):
        self.s.create_session(k)
        self.s.add_message(k,self.msg('assistant',v,self.dt,'fixture',7))
        return k
    def read(self,h):
        r,=self.s.get_messages(h)
        assert r.role=='assistant' and r.model_used=='fixture' and r.tokens_used==7
        return r.content
