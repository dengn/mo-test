from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.m=m
        self.file=Path(local)
    def write(self,k,v):
        assert self.m.save_feedback(k,'good',v,self.file)
        return [k,v]
    def read(self,h):
        k,ctx=h
        record,=self.m.get_feedback_by_context(ctx,self.file)
        assert record['memory_id']==k and record['feedback']=='good' and record['timestamp']
        return record['session_context']
