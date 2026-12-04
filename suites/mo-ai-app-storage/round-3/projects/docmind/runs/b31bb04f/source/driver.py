from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.ChatStore(Path(local))
    def write(self,k,v):
        self.s.append_turn(k,'question',v,sources_json='[2]',trajectory_json='[3]')
        return k
    def read(self,h):
        a,b=self.s.get_messages(h)
        assert a.role=='user' and a.content=='question' and b.role=='assistant' and json.loads(b.sources_json)==[2] and json.loads(b.trajectory_json)==[3]
        return b.content
