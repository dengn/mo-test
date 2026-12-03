from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m.CallTranscriptStore(Path(local).parent)
    def write(self,k,v):
        c,created=self.s.ensure_live_call(k,at=15.0)
        assert created
        line=self.s.add_speech(c.id,user_id='speaker',said_at=16.,seconds=2.5,text=v)
        assert line and self.s.end_call(c.id,at=19.)
        return [c.id,line.id]
    def read(self,h):
        line,=self.s.lines(h[0])
        assert line.id==h[1] and line.user_id=='speaker' and line.kind=='speech' and line.seconds==2.5 and self.s.call(h[0]).ended_at==19.
        return line.text
