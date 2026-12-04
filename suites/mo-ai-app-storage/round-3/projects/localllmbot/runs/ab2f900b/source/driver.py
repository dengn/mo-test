from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.Database(os.getenv('X50_URL','sqlite:///'+local))
    def write(self,k,v):
        try:self.s.add_session(k,13,True,'fixture','question',v)
        finally:self.s.session.remove()
        return k
    def read(self,h):
        try:
            row=self.s.get_session(h,1)
            assert row.question=='question' and row.use_whisper and row.llm_model_name=='fixture'
            return row.answer
        finally:self.s.session.remove()
