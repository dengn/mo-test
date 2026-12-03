from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        import asyncio
        from langchain_core.messages import HumanMessage
        self.message=HumanMessage
        self.loop=asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever,daemon=True).start()
        self.run_async=lambda coroutine: asyncio.run_coroutine_threadsafe(coroutine,self.loop).result(timeout=40)
        self.s=m
    def write(self,k,v):
        async def put():
            hist=self.s.get_session_history(k)
            await hist.aadd_messages([self.message(content=v)])
            if hist.async_engine.url.get_backend_name()=='sqlite':await hist.async_engine.dispose()
        self.run_async(put())
        return k
    def read(self,h):
        async def get():
            history=self.s.get_session_history(h)
            msg,=await history.aget_messages()
            if history.async_engine.url.get_backend_name()=='sqlite':await history.async_engine.dispose()
            assert msg.type=='human'
            return msg.content
        return self.run_async(get())
