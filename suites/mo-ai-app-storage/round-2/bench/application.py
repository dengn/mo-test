"""Invoke the selected repository's storage API on deterministic application inputs."""
import importlib.util, json, os, sys
from pathlib import Path

class Client:
    def __init__(self,case,kind,target):
        self.case=case; self.key=key=case['key']
        project=Path(os.environ.get('X50_SOURCE_ROOT',Path(__file__).resolve().parents[1]/'projects'/key))
        file=project/('upstream' if kind=='reference' else 'adapted')/case['module']
        db=str(Path(target).absolute()) if kind=='reference' else target
        local=str(Path(os.environ['X50_RUN_DIR'])/'reference.sqlite')
        if kind=='reference':
            os.environ.pop('X50_DATABASE',None)
            os.environ.pop('X50_URL',None)
        else:
            os.environ['X50_DATABASE']=db
            os.environ['X50_URL']='mysql+pymysql://root:111@127.0.0.1:16051/'+db
        if key=='z3agent':
            os.environ.update(GEMINI_API_KEY='offline-fixture',MODEL_NAME='offline')
        if key=='mengram':
            # The app imports the model package even when supplied with an offline encoder.
            # Fail fast if the embedding fixture is ever bypassed.
            if importlib.util.find_spec('sentence_transformers') is None:
                import types
                optional=types.ModuleType('sentence_transformers')
                class UnusedModel:
                    def __init__(self,*a,**kw):raise RuntimeError('unexpected model construction')
                optional.SentenceTransformer=UnusedModel
                sys.modules['sentence_transformers']=optional
        if key=='smartanswer':
            sys.path.append(str(Path(os.environ['X50_ROOT'])/'envs/smartanswer-extra'))
            sys.path.append('/workspace/mo-ai-dec/current-batch/pgref-venv/lib/python3.12/site-packages')
        modname='tested_'+key
        if key=='alice':modname='ai_chat_tools.database'
        if key=='codebasemcp':modname='semantic_search.vector_store'
        if key=='inspecteval':modname='inspect_ai._util.kvstore'
        tree=project/('upstream' if kind=='reference' else 'adapted')
        if key=='aimemo':sys.path.insert(0,str(tree/'backend'))
        if (tree/'src').is_dir():sys.path.insert(0,str(tree/'src'))
        spec=importlib.util.spec_from_file_location(modname,file)
        sys.path.insert(0,str(file.parent))
        sys.path.insert(0,str(project/("upstream" if kind=="reference" else "adapted")))
        if key=='transcription':
            import types
            package=types.ModuleType('server.database')
            package.__path__=[str(file.parent)]
            server=types.ModuleType('server')
            server.__path__=[str(file.parent.parent)]
            sys.modules.update({'server':server,'server.database':package})
        mod=importlib.util.module_from_spec(spec);sys.modules[spec.name]=mod;spec.loader.exec_module(mod)
        self.mod=mod
        self.custom=None
        if (project/'driver.py').exists():
            driver_spec=importlib.util.spec_from_file_location('case_driver_'+key,project/'driver.py')
            driver=importlib.util.module_from_spec(driver_spec);driver_spec.loader.exec_module(driver)
            self.custom=driver.App(mod,local,kind)
        elif key=='aitutor':self.store=mod.TutorialDatabase(local)
        elif key=='corsie':self.store=mod.DatabaseManager(local)
        elif key=='ragtutor':self.store=mod.SQLiteDatabase(local)
        elif case['kind']=='history':
            from langchain_core.messages import HumanMessage
            self.message=HumanMessage
        else:raise KeyError(key)

    def expected(self,key,value):
        if self.custom and hasattr(self.custom,'expected'):return self.custom.expected(key,value)
        return value

    def write(self,key,value):
        if self.custom:return self.custom.write(key,value)
        if self.key=='aitutor':
            handle=self.store.create_conversation(key,'algebra')
            self.store.add_message(handle,'user',value,'exercise')
            return handle
        if self.key=='corsie':
            handle=self.store.create_session(key).id
            self.store.add_message(handle,'user',value,{'unit':'replay'})
            return handle
        if self.key=='ragtutor':
            assert self.store.create_conversation(key,'题目','tutor','offline')
            assert self.store.add_message(key,'user',value,True,'code')
            return key
        if self.case['kind']=='history':
            history=self.mod.get_session_history(key)
            try:history.add_message(self.message(content=value))
            finally:history.engine.dispose()
            return key
        raise KeyError(self.key)

    def read(self,handle):
        if self.custom:return self.custom.read(handle)
        if self.key=='aitutor':
            row,=self.store.get_conversation_history(handle)
            assert (row['role'],row['message_type'])==('user','exercise')
            return row['content']
        if self.key=='corsie':
            msg,=self.store.get_messages(handle)
            assert (msg.role,msg.metadata)==('user',{'unit':'replay'})
            return msg.content
        if self.key=='ragtutor':
            msg,=self.store.get_conversation_messages(handle)
            assert (msg['role'],msg['attachment_type'])==('user','code')
            return msg['content']
        if self.case['kind']=='history':
            history=self.mod.get_session_history(handle)
            try:
                msg,=history.messages
                assert msg.type=='human'
                return msg.content
            finally:history.engine.dispose()
        raise KeyError(self.key)
