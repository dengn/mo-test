from pathlib import Path
import os
import json
import hashlib
import threading

class App:
    def __init__(self,m,local,kind):
        import ast
        from server.database import database as db
        (Path(local).parent/'notebook/database').mkdir(exist_ok=True,parents=True)
        db.set_data_directory(Path(local).parent/'notebook')
        base=Path(m.__file__).parent
        revision=base/'migrations/versions/008_add_profiles_table.py'
        # Execute the actual two SQL statements from the upstream profile-table migration.
        # Version 008 has no bind parameters or computed DDL in upgrade().
        tree=ast.parse(revision.read_text())
        upgrade=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='upgrade')
        statements=[x.args[0].args[0].value for node in upgrade.body if isinstance(node,ast.Expr) and isinstance((x:=node.value),ast.Call) and isinstance(x.func,ast.Attribute) and x.func.attr=='execute']
        assert len(statements)==2
        with db.get_connection() as c:
            for sql in statements:c.execute(sql)
            c.commit()
        self.s=m
    def write(self,k,v):
        return [self.s.create_profile(name=k,description=v,schema_version='1.0',public_fields={'language':'zh'},private_field_refs={'token':'fixture-ref'}),k]
    def read(self,h):
        r=self.s.get_profile(h[0])
        assert r['name']==h[1] and r['public_fields']=={'language':'zh'} and r['private_field_refs']=={'token':'fixture-ref'}
        assert 'private_field_refs' not in self.s.to_public_dict(r)
        return r['description']
