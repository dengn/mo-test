"""Audit completed evidence against source pins and publish an atomic, local progress report."""
import argparse
import collections
import csv
import datetime
import hashlib
import json
import os
from pathlib import Path
import tempfile

ROOT=Path(__file__).resolve().parents[1]
RESULTS=ROOT/'results'

def read(p):
    return json.loads(p.read_bytes())

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def atomic(path,data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as stream:
        stream.write(data)
    os.replace(stream.name,path)

def audit_project(project,live,catalog):
    manifest=read(project/'case.json')
    v=read(project/'verified.json')
    run=project/'runs'/v['run']
    identity=catalog[manifest['github_id']]
    assert v['project']==identity['repository']==manifest['repository']
    assert v['app_commit']==identity['commit']==manifest['commit']
    assert v['engine']['commit']==live['commit'] and v['engine']['binary_sha256']==live['binary_sha256']
    snapshot=run/'source'
    source_status='snapshot'
    if not snapshot.exists():
        snapshot=project
        source_status='source hashes only'
    case=read(snapshot/'case.json')
    module=case['module']
    assert sha(snapshot/'adapted'/module)==v['source_sha256']==case['adapted_sha256']
    assert sha(snapshot/'upstream'/module)==case['source_sha256']
    directory=RESULTS/'identities'/project.name
    upstream_tree=read(directory/'tree.json')
    assert upstream_tree['sha']==manifest['commit']
    metadata=read(directory/'info.json')
    assert metadata['id']==manifest['github_id'] and not metadata['archived'] and not metadata['fork']
    attestation=read(directory/'verified.json')
    for license_name in attestation['licenses']:
        contents=(directory/license_name).read_bytes()
        digest=hashlib.sha1(b'blob '+str(len(contents)).encode()+b'\0'+contents).hexdigest()
        assert any(ent['sha']==digest and ent['path']==license_name for ent in upstream_tree['tree'])
    tree={entry['path']:entry['sha'] for entry in upstream_tree['tree'] if entry['type']=='blob'}
    blobs={}
    for p in sorted((snapshot/'upstream').rglob('*')):
        if not p.is_file() or '__pycache__' in p.parts or p.suffix not in ('.py','.sql'):continue
        relative=p.relative_to(snapshot/'upstream').as_posix()
        contents=p.read_bytes()
        hashed=hashlib.sha1(b'blob '+str(len(contents)).encode()+b'\0'+contents).hexdigest()
        assert tree.get(relative)==hashed,(case['repository'],relative,'upstream blob mismatch')
        blobs[relative]=hashed
    for file,h in v['harness'].items():
        copy=(run/'harness'/file) if (run/'harness'/file).exists() else RESULTS/'harness'/(h+'.py')
        assert sha(copy)==h,(file,h)
    ref=read(run/'reference/reference.json');functional=read(run/'functional/functional.json')
    assert ref['fixture_0']==functional['fixture_0'] and ref['fixture_1']==functional['fixture_1']
    whole=[]
    for name,record in functional.items():
        if 'error' not in record:assert ref[name]==record
        whole.append({'bytes':record['bytes'],'reference_ok':'error' not in ref[name],'matrixone_ok':'error' not in record,'matrixone_error':record.get('error')})
    phases={}
    for phase in ('shared','capacity'):
        folder=run/phase
        native=read(folder/'native-tables.json')
        levels=read(folder/'levels.json')
        cold=read(folder/'cold.json')
        journal=folder/'journal.jsonl'
        assert sha(journal)==cold['journal_sha256']==v['phases'][phase]['journal']
        receipts=[json.loads(line) for line in journal.read_text().splitlines()]
        n=len(receipts)
        assert n==len({r[0] for r in receipts})==cold['verified']==v['phases'][phase]['recovered']
        assert len({json.dumps(r[1],sort_keys=True,ensure_ascii=False) for r in receipts})==n
        assert sum(native.values())>0 and n>0
        assert sum(l['errors'] for l in levels)==v['phases'][phase]['errors']
        if phase=='shared':
            for profile in ['read','write','mixed']:
                assert any(l['profile']==profile and l['clients']>=2 and l['acks'] and not l['errors'] for l in levels)
                assert any(l['profile']==profile and l.get('stop') for l in levels)
            assert any(l.get('sustained') and l['acks'] for l in levels)
        else:
            assert max(l['acked_keys'] for l in levels)==n and any(l.get('stop') for l in levels)
            assert len({l['target_keys'] for l in levels if l['acked_keys']==l['target_keys'] and not l['errors']})>=2
        peaks={k:round(max(l['ops_s'] for l in levels if l['profile']==k and l['acks'] and not l['errors']),2)
               for k in {l['profile'] for l in levels if l['acks'] and not l['errors']}}
        phases[phase]={'recovered':n,'errors':sum(l['errors'] for l in levels),'levels':len(levels),
                       'ops_s':peaks,'highest_clients':max(l['clients'] for l in levels),
                       'termination':[{'profile':l['profile'],'clients':l['clients'],'reason':l['stop']} for l in levels if l.get('stop')],
                       'error_examples':sorted({e for l in levels for e in l['examples']}),
                       'tables':native,'journal':sha(journal)}
    return {'repository':v['project'],'github_id':manifest['github_id'],'commit':v['app_commit'],'source_files':blobs,
            'scope':case['scope'],'evidence':str(run.relative_to(ROOT)),'source_provenance':source_status,'completed':v['completed'],
            'payloads':whole,**phases}

def main():
    projects=[read(p) for p in (ROOT/'projects').glob('*/case.json')]
    catalog={p['github_id']:p for p in projects}
    prior=read(RESULTS/'prior-150.json')
    assert len(prior)==150 and len(catalog)==len(projects)
    assert not (set(map(int,prior)) & set(catalog))
    assert len({p['source_sha256'] for p in projects})==len(projects)
    live=read(RESULTS/'live-build.json')
    rows=[];issues=[]
    for manifest in sorted((ROOT/'projects').glob('*/verified.json')):
        try:rows.append(audit_project(manifest.parent,live,catalog))
        except Exception as exc:issues.append({'key':manifest.parent.name,'error':repr(exc)})
    assert len(rows)==len(set(x['github_id'] for x in rows))
    report={'verified':len(rows),'prepared':len(list((ROOT/'projects').glob('*/READY'))),'target':50,'engine':live,'audit_failures':issues,
           'updated_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'cases':rows}
    atomic(RESULTS/'audited.json',json.dumps(report,indent=2,ensure_ascii=False).encode())
    print('verified',len(rows),'audit exceptions',issues,flush=True)
    if issues:raise SystemExit(2)
if __name__=='__main__':main()
