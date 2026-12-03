from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        self.m=m
        m.ConversationStateRow.__table__.create(m.engine,checkfirst=True)
    def write(self,k,v):
        with self.m.Session(self.m.engine) as session:
            self.m.save_conversation_state(session,k,'location',{'answer':v,'unit':'celsius'})
            session.commit()
        return k
    def read(self,h):
        with self.m.Session(self.m.engine) as session:
            row=self.m.get_conversation_state(session,h)
            assert row.step=='location' and row.chat_id==h
            state=json.loads(row.data)
            assert state['unit']=='celsius'
            return state['answer']
