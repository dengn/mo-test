"""Read-only check of rows hidden by a source-relative SQLite file test after migration."""
from pathlib import Path
import fcntl,hashlib,json,os,sys
from deep_case import R,sql,payload
def run():
    key='lasagna'
    failed=next(p.parent for p in (R/'projects'/key/'runs').glob('*/failure.json') if "cold" in p.read_text())
    db=f'x200_lasagna_{failed.name}_shared'
    actual={}
    with (R/'results/.load.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        with sql(db) as conn,conn.cursor() as cur:
            cur.execute('SELECT `key`,value FROM responses')
            actual=dict(cur.fetchall())
    rows=[json.loads(s) for s in (failed/'shared/journal.jsonl').read_text().splitlines()]
    checked=0
    for n,handle in rows:
        digest=hashlib.sha256(json.dumps(['local',17,'fixture',handle],separators=(',',':')).encode()).hexdigest()
        assert actual[digest]==payload(n)
        checked+=1
    report=dict(application='dolev31/lasagna',original_failed_run=failed.name,database=db,receipts=len(rows),sql_rows=len(actual),confirmed_matching_values=checked,original_fresh_process_log=str((failed/'shared/run.log').relative_to(R)),reason='The SQLite file-presence shortcut returned a cache miss on a new process before querying the remote database.')
    (R/'results/lasagna-cold.json').write_text(json.dumps(report,indent=2))
    print(checked,flush=True)
if __name__=='__main__':run()
