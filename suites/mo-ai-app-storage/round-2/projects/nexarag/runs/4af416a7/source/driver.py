from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.s=m
        if kind=='reference':
            from sqlalchemy import event
            from sqlalchemy.engine import Engine
            @event.listens_for(Engine,'do_connect')
            def redirect_path(dialect,rec,args,kwargs):
                if args and args[0]=='/data/chat_conversations.db':args[0]=local
    def write(self,k,v):
        s=self.s.get_session_history(k)
        try:
            s.add_user_message(v)
            s.add_ai_message('ack')
        finally:s.engine.dispose()
        return k
    def read(self,h):
        d=self.s.get_session_summary(h)
        assert d['message_count']==2 and d['session_id']==h and d['last_message']=='ack'
        return d['first_message']
