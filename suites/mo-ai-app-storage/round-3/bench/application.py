"""Load the pinned application storage implementation and its project-specific driver."""
import importlib.util
import os
import shutil
from pathlib import Path
import sys
import threading

def load(name, path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec)
    sys.modules[name]=module
    spec.loader.exec_module(module)
    return module

class Client:
    def __init__(self,case,kind,target):
        root=Path(os.environ['X50_SOURCE_ROOT'])
        tree=root/('upstream' if kind=='reference' else 'adapted')
        scratch=Path(os.environ['X50_RUN_DIR'])
        if case['key'] in ('firefly','completerag'):
            # The original modules initialize source-relative data files during import.
            tree=Path(shutil.copytree(tree,scratch/'runtime-module',dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.db','*.sqlite')))
        local=str(scratch/'reference.sqlite')
        if kind=='reference':
            os.environ.pop('X50_DATABASE',None)
            os.environ.pop('X50_URL',None)
        else:
            os.environ['X50_DATABASE']=target
            os.environ['X50_URL']='mysql+pymysql://root:111@127.0.0.1:16061/'+target
        driver=load('case_driver',root/'driver.py')
        for path in [tree,tree/'src',tree/Path(case['module']).parent]:
            sys.path.insert(0,str(path))
        if hasattr(driver,'prepare'):
            driver.prepare(local,kind)
        app=load('tested_'+case['key'],tree/case['module'])
        self.driver=driver.App(app,local,kind)
        # These application stores keep a single DB-API connection on the object.
        # Open a genuine application store for each concurrent client.
        single_connection={'cjarvis','personalbot','perquire','queryx','soul',
                           'econlab','amiretrieval','chunktuner','ragharness','simba','dualign'}
        self.per_thread=kind!='reference' and case['key'] in single_connection
        if self.per_thread:
            self.local=threading.local()
            self.local.driver=self.driver
            self.init_lock=threading.Lock()
            self.build_driver=lambda:driver.App(app,local,kind)
    def current_driver(self):
        if not self.per_thread:
            return self.driver
        if not hasattr(self.local,'driver'):
            with self.init_lock:
                self.local.driver=self.build_driver()
        return self.local.driver
    def write(self,k,v):return self.current_driver().write(k,v)
    def read(self,h):return self.current_driver().read(h)
    def expected(self,k,v):return self.driver.expected(k,v) if hasattr(self.driver,'expected') else v
