"""Replay one immutable completed case against this batch's pinned local engine."""
import argparse,datetime,json,os,shutil,subprocess,sys,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('case',help='case directory name, e.g. aimemo')
    ns=cli.parse_args()
    if not ns.case.isalnum():cli.error('case name must be alphanumeric')
    case=ROOT/'projects'/ns.case
    v=json.loads((case/'verified.json').read_bytes())
    run=case/'runs'/v['run']
    if not (run/'source').is_dir():raise RuntimeError('Immutable source snapshot required')
    base=ROOT/'replays'/ns.case/(datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ-')+uuid.uuid4().hex[:8])
    base.mkdir(parents=True,exist_ok=False)
    shutil.copytree(run/'harness',base/'bench',ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copytree(run/'source',base/'projects'/ns.case,ignore=shutil.ignore_patterns('__pycache__','*.db','*.sqlite'))
    for name in ('envs','deps'):(base/name).symlink_to(ROOT/name,target_is_directory=True)
    out=base/'results';out.mkdir()
    shutil.copyfile(ROOT/'results/live-build.json',out/'live-build.json')
    (out/'.load.lock').symlink_to(ROOT/'results/.load.lock')
    env=dict(os.environ,X50_ROOT=str(base),OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',HF_HUB_OFFLINE='1',OTEL_SDK_DISABLED='true')
    env.pop('X50_SOURCE_ROOT',None)
    subprocess.run([sys.executable,str(base/'bench/deep_case.py'),ns.case],cwd=base,env=env,check=True)
    print(base,flush=True)
if __name__=='__main__':main()
