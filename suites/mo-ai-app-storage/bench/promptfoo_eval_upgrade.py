"""Preserve historical application data during a trace migration with an unresolved evaluation ID."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

import pymysql
from component_trial import dump

def main(stage):
    root=Path(__file__).resolve().parents[1]
    out=root/'results'
    assert re.fullmatch(r"sweep_promptfoo_eval_upgrade_[0-9a-f]{8}_[0-9]+",stage)
    with (out/".measurement-window.lock").open("a") as gate:
        fcntl.flock(gate,fcntl.LOCK_EX)
        folder=out/stage
        folder.mkdir()
        att=json.loads(subprocess.check_output([root/'venv/bin/python',root/'bench/main_ready.py'],text=True))
        dump(folder/'service-identity.json',att)
        from workload_metadata import snapshot
        snapshot('promptfoo',folder,'existing-traces-and-evaluation-lifecycle')
        with pymysql.connect(host='127.0.0.1',port=16001,user='root',password='111',autocommit=True) as db, db.cursor() as cursor:
            cursor.execute('CREATE DATABASE `'+stage+'`')
        owner=folder/'owner'
        owner.mkdir()
        candidate=root/'sources/promptfoo-eval-ownership'
        previous=root.parent/'sources/promptfoo'
        url='mysql://root:111@127.0.0.1:16001/'+stage
        def call(src,phase,label,fail=False,config=owner):
            receipt=folder/(label+'.json')
            env=dict(os.environ,PROMPTFOO_CASE_SOURCE=str(src.resolve()),PROMPTFOO_CONFIG_DIR=str(config),PROMPTFOO_DISABLE_TELEMETRY='1',PROMPTFOO_DISABLE_FILE_LOGGING='true',PROMPTFOO_TRACE_MATRIXONE_URL=url)
            env.pop('PROMPTFOO_TRACE_EVALUATION_BACKEND',None)
            with (folder/(label+'.log')).open('wb') as log:
                proc=subprocess.run([root/'npm-vane/node_modules/.bin/tsx',root/'bench/promptfoo-evaluation-case.ts',phase,receipt],
                                    cwd=root,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=150)
            if fail:
                assert proc.returncode, label
                message=(folder/(label+'.log')).read_text()[:1600]
                dump(receipt,dict(exit=proc.returncode,error=message))
                return message
            proc.check_returncode()
            return json.loads(receipt.read_text())
        write=call(previous,'write','legacy-write')
        before=call(previous,'before','legacy-before')
        assert before['orphan']
        issue=call(candidate,'before','migration-rejected',True)
        assert 'foreign key' in issue.lower(),issue
        assert call(previous,'before','retained-after-rejection')==before
        with sqlite3.connect(owner/'promptfoo.db') as db:
            db.execute("INSERT INTO evals(id) VALUES('missing')")
        assert call(candidate,'before','migration-applied')==before
        call(candidate,'large','long-fields')
        long=call(candidate,'before','read-upgraded-fields')
        assert all(any(s[p+'Bytes']==1048576 and s[p+'Sha256']==hashlib.sha256(b'x'*1048576).hexdigest() for s in long['signatures']) for p in ('name','status'))
        call(candidate,'rollback','roll-back-deletion')
        assert call(candidate,'after','visible-after-rollback')==long
        call(candidate,'recreate','replace-existing-evaluation')
        after=call(candidate,'after','recovered-after-id-reuse')
        assert after==dict(long,deleted=False,deletedEvaluationResults=0)
        other=folder/'other-source';other.mkdir()
        with sqlite3.connect(other/'promptfoo.db') as db:db.execute('CREATE TABLE evals (id TEXT PRIMARY KEY)')
        refused=call(candidate,'after','different-evaluation-database',True,other)
        assert 'different Promptfoo evaluation database' in refused,refused
        assert call(candidate,'after','original-owner-still-readable')==after
        patch=subprocess.check_output(['git','-C',candidate,'diff','HEAD'])
        dump(folder/'verified.json',dict(build=att['sha'],binary_sha256=att['binary_sha256'],candidate_sha256=hashlib.sha256(patch).hexdigest(),
            legacy_orphan_preserved_on_rejected_migration=True,legacy_app_sha256=hashlib.sha256(subprocess.check_output(['git','-C',previous,'diff','HEAD'])).hexdigest(),
            existing_traces_preserved=True,restored_parent='missing',native_span_name_and_status_after_upgrade=1048576,
            rolled_back_parent_deletion_preserved_trace=True,committed_delete_and_recreate_hid_old_trace=True,
            refused_different_source=True,legacy_fields=write['fields']))
if __name__=='__main__':main(sys.argv[1])
