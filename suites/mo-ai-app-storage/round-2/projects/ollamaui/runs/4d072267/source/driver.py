from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m
        m.config._HOME_CONFIG_PATH=str(Path(local).parent/'aiui.json')
        m.config.set_aiui_base_dir(str(Path(local).parent))
        m.init_db()
    def write(self,k,v):
        h=self.s.create_conversation('fixture',k,True)
        self.s.add_message(h,'user',v,'fixture',['synthetic.png'])
        return h
    def read(self,h):
        row,=self.s.get_messages(h)
        assert row['images']==['synthetic.png'] and row['model']=='fixture'
        return row['content']
