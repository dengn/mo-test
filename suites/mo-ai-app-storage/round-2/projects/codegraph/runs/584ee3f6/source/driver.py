from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        import asyncio
        self.loop=asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever,daemon=True).start()
        self.call=lambda c:asyncio.run_coroutine_threadsafe(c,self.loop).result(timeout=45)
        self.m=m
        self.graph=m.GraphStore(local)
    def write(self,k,v):
        m=self.m
        a=m.GraphNode(k+'a',m.NodeType.FUNCTION,'caller',k+'.py')
        b=m.GraphNode(k+'b',m.NodeType.FUNCTION,'callee',k+'.py',{'body':v})
        self.call(self.graph.ingest([a,b],[m.GraphEdge(a.id,b.id,m.EdgeType.CALLS)]))
        return k
    def read(self,h):
        row,=self.call(self.graph.get_neighbors(h+'a',self.m.EdgeType.CALLS))
        assert row.id==h+'b' and row.file_path==h+'.py' and row.name=='callee'
        return row.properties['body']
