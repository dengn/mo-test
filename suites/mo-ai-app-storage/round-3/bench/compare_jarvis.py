"""Compare per-client schema setup with initializing each target database once."""
from audit_campaign import ROOT,RESULTS,read,atomic
import json
def main():
    project=ROOT/'projects/cjarvis'
    mark=read(project/'verified.json')
    current=project/'runs'/mark['run']
    old=next(p.parent for p in sorted(project.glob('runs/*/verified-at-completion.json'))
             if 'self.per_thread' in (p.parent/'harness/application.py').read_text() and
             '_initialized_databases' not in (p.parent/'source/adapted/src/jarvis/conversation_store.py').read_text())
    assert '_initialized_databases' in (current/'source/adapted/src/jarvis/conversation_store.py').read_text()
    result=dict(repo=mark['project'],commit=mark['app_commit'],engine=mark['engine']['commit'])
    for name,run in [('before',old),('after',current)]:
        levels=read(run/'shared/levels.json')
        result[name]=dict(evidence=str(run.relative_to(ROOT)),confirmed_shared=read(run/'shared/cold.json')['verified'],confirmed_capacity=read(run/'capacity/cold.json')['verified'],error_tiers=[dict(profile=l['profile'],clients=l['clients'],count=l['errors'],messages=l['examples']) for l in levels if l['errors']])
    before=read(RESULTS/'size-mix/cjarvis'/old.name/'status.json')
    detail=(ROOT/before['path']/'load/run.log').read_text()
    assert 'executescript(SCHEMA)' in detail and '20706' in detail
    result['constructor_trace']=before['path']+'/load/run.log'
    assert result['before']['error_tiers'] and not result['after']['error_tiers']
    atomic(RESULTS/'jarvis-schema-comparison.json',json.dumps(result,indent=2).encode())
if __name__=='__main__':main()
