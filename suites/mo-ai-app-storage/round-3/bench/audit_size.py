"""Audit mixed-size receipts, individual outputs and process separation."""
from pathlib import Path
import json
from audit_campaign import ROOT,RESULTS,atomic,read
def main():
    data=read(RESULTS/'audited.json')
    rows=[]
    for case in data['cases']:
        evidence=Path(case['evidence'])
        where=RESULTS/'size-mix'/evidence.parts[1]/evidence.name/'status.json'
        if not where.exists():continue
        s=read(where)
        if s.get('passed'):
            run=ROOT/s['path']
            cold=read(run/'cold/verified.json')
            baseline=read(run/'reference/receipts.json')
            load=read(run/'load/receipts.json')
            assert read(run/'load/process.json')['pid']!=cold['pid']
            assert s['commit']==data['engine']['commit']
            assert cold['recovered']==29==len(load)==len(baseline)==len(set(x['key'] for x in load))
            assert [(x['key'],x['sha256']) for x in baseline]==[(x['key'],x['sha256']) for x in load]
            assert [x['sha256'] for x in load]==cold['digests']
            for entry in load:assert entry['width'] in (1024,16384,131072)
            levels=read(run/'load/levels.json')
            assert [x['clients'] for x in levels]==[1,4,8]
            s['levels']=levels
        s['repo']=case['repository']
        rows.append(s)
    out=dict(expected=data['verified'],checked=len(rows),passed=sum(bool(s.get('passed')) for s in rows),rows=rows)
    atomic(RESULTS/'size-audit.json',json.dumps(out,indent=2,ensure_ascii=False).encode())
    print('Mixed-width verification:',out['passed'],'of',out['expected'],flush=True)
if __name__=='__main__':main()
