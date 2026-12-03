from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m.ChatDatabase(local)
    def write(self,k,v):
        h=self.s.create_session(k,'test')
        self.s.add_message(h,v,'user',{'source':'document'})
        return h
    def read(self,h):
        row,=self.s.get_messages(h)
        assert row['sender']=='user' and row['metadata']=={'source':'document'}
        assert self.s.get_session(h)['message_count']==1
        return row['content']
