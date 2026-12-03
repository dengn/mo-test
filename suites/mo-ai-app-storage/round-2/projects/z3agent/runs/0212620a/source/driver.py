from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m.TelegramMemory(db_path=local,database_url=os.environ.get('X50_URL'))
    def write(self,k,v):
        self.s.save_interaction(k,v,'ack')
        return k
    def read(self,h):
        text=self.s.get_history(h)
        assert text.startswith('User: ') and text.endswith('\nBot: ack')
        return text[6:-9]
