"""Cross-check post-migration readback evidence and list SQL for each tested application."""
import csv,io,json
from pathlib import Path
from audit_campaign import ROOT,RESULTS,atomic,read,sha
def main():
    main=read(RESULTS/'audited.json');rows=[];unavailable=[]
    for case in main['cases']:
        failures=[v['bytes'] for v in case['payloads'] if v['reference_ok'] and not v['matrixone_ok']]
        if not failures:continue
        run=Path(case['evidence']);key=run.parts[1];receipt=RESULTS/'wide-payloads'/key/run.name/'status.json'
        if not receipt.exists():unavailable.append(key);continue
        record=read(receipt);p=ROOT/record['path']
        assert record['narrow_run']==run.name and record['repository']==case['repository']
        row={'project':case['repository'],'key':key,'narrow_run':run.name,'first_rejected_bytes':min(failures),'path':record['path'],'passed':record['passed']}
        if record['passed']:
            cold=read(p/'cold.json');items=[json.loads(v) for v in (p/'receipts.jsonl').read_text().splitlines()]
            assert cold['concurrency']==[1,2,4]
            assert cold['recovered']==record['recovered']==len({r['k'] for r in items})==len(items)==7
            assert all(r['width']==131072 for r in items)
            statements=(p/'migration.sql').read_text().strip().splitlines()
            assert all(stmt.startswith('ALTER TABLE ') for stmt in statements)
            row.update(recovered=cold['recovered'],input_bytes=cold['bytes_per_input'],statements=statements,journal_sha256=sha(p/'receipts.jsonl'))
        else:row.update(error=record['error'])
        rows.append(row)
    table=io.StringIO();csvout=csv.writer(table);csvout.writerow(['project','narrow_run','first_rejected_input_bytes','post_migration_passed','recovered','input_bytes','migration_sql','evidence'])
    for r in rows:csvout.writerow([r['project'],r['narrow_run'],r['first_rejected_bytes'],r['passed'],r.get('recovered',''),r.get('input_bytes',''),' '.join(r.get('statements',[])),r['path']])
    atomic(RESULTS/'width-migrations.csv',table.getvalue().encode())
    result={'deep_verified':main['verified'],'eligible':len(rows)+len(unavailable),'passed':sum(r['passed'] for r in rows),'pending':unavailable,'rows':rows}
    atomic(RESULTS/'wide-audit.json',json.dumps(result,ensure_ascii=False,indent=2).encode())
    print('wide',result['passed'],'of',result['eligible'],'pending',len(unavailable))
if __name__=='__main__':main()
