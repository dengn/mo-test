from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m.Database(Path(local))
    def write(self,k,v):
        self.s.create_session(k,'zh','en','test')
        self.s.add_message(k,v,'translation','zh','en',1)
        return k
    def read(self,h):
        msg,=self.s.get_session_messages(h)
        assert (msg.source_language,msg.target_language,msg.sequence,msg.target_text)==('zh','en',1,'translation')
        return msg.source_text
