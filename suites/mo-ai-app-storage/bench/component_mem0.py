import json
import os
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from threading import Thread
from sqlalchemy.engine import make_url

async def exercise(url,out,kind):
    """Mem0 Memory.add with a loopback embedding model and a local Qdrant sidecar, public change history and ten-message retention after reconnection."""
    os.environ['MEM0_TELEMETRY']='False'
    os.environ['MEM0_DIR']=str(out/'private-mem0')
    from mem0 import Memory
    class Embeddings(BaseHTTPRequestHandler):
        def do_POST(self):
            payload=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            assert self.path=='/v1/embeddings'
            values=payload['input']
            if isinstance(values,str):values=[values]
            result={"object":"list","model":"local","data":[{"index":i,"object":"embedding","embedding":[1.0,float(i+1),0.5,0.25]} for i in range(len(values))],"usage":{"prompt_tokens":1,"total_tokens":1}}
            data=json.dumps(result).encode()
            self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
        def log_message(self,*args):pass
    provider=ThreadingHTTPServer(('127.0.0.1',0),Embeddings)
    Thread(target=provider.serve_forever,daemon=True).start()
    base=f'http://127.0.0.1:{provider.server_port}/v1'
    loc=make_url(url)
    config={'history_db_path':loc.database if kind=='sqlite' else loc.set(drivername='matrixone+pymysql').render_as_string(hide_password=False),
            'embedder':{'provider':'openai','config':{'model':'local','api_key':'fixture','openai_base_url':base,'embedding_dims':4}},
            'llm':{'provider':'openai','config':{'api_key':'fixture','openai_base_url':base,'model':'local'}},
            'vector_store':{'provider':'qdrant','config':{'path':str(out/('vectors-'+kind)),'collection_name':'notes','embedding_model_dims':4}}}
    def close(m):
        m.db.close()
        m.vector_store.client.close()
    try:
        app=Memory.from_config(config)
        record=app.add('我喜欢苹果 🪶',user_id='u1',infer=False)
        mid=record['results'][0]['id']
        assert app.history(mid)[0]['new_memory']=='我喜欢苹果 🪶'
        for i in range(13):
            app.db.save_messages([{'role':'user','name':'A','content':f'消息 {i}'}],'s1')
        app.db.save_messages([{'role':'assistant','content':'隔离'}],'s2')
        close(app)
        cold=Memory.from_config(config)
        h=cold.history(mid)
        rows=[(x['role'],x['name'],x['content']) for x in cold.db.get_last_messages('s1')]
        assert len(h)==1 and h[0]['new_memory']=='我喜欢苹果 🪶' and not h[0]['is_deleted']
        assert rows==[('user','A',f'消息 {i}') for i in range(3,13)]
        assert cold.db.get_last_messages('s2')[0]['content']=='隔离'
        close(cold)
        return {'history':[(r['event'],r['new_memory'],r['old_memory'],r['is_deleted']) for r in h],'messages':rows}
    finally:
        provider.shutdown();provider.server_close()
