from pathlib import Path
import os, threading, json, hashlib

class App:
    def __init__(self,m,local,kind):
        self.s=m.SqliteLlmCache(m.LlmCacheConfig(enabled=True,path=Path(local),namespace='eval'))
        self.key=lambda k:m.make_cache_key(task_type='grade',provider='local',model='fixture',prompt_hash='q',rendered_input={'question':k},decoding={'n':1},tool_schema_mode='none')
    def write(self,k,v):
        self.s.set(self.key(k),{'score':3,'reason':v})
        return k
    def read(self,h):
        r=self.s.get(self.key(h))
        assert r['score']==3
        return r['reason']
