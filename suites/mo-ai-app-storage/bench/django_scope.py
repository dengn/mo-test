import contextlib,json,os,subprocess,sys
from pathlib import Path
from sqlalchemy.engine import make_url

def exercise_django(project,url,out,kind):
    root=Path(__file__).resolve().parents[1]
    receipt=out/(kind+"-business.json")
    env=dict(os.environ,APP_RECEIPT=str(receipt),APP_TRIAL_KIND=kind)
    with contextlib.ExitStack() as stack:
        if kind=="postgres":
            os.environ["XDG_RUNTIME_DIR"]=str(out)
            from pgserver import get_server
            p=get_server(out/"pg-ref",cleanup_mode="stop");stack.callback(p.cleanup)
            info=p.get_postmaster_info()
            env["APP_REFERENCE_DB"]=json.dumps({"ENGINE":"django.db.backends.postgresql","HOST":str(info.socket_dir),"NAME":"postgres","USER":"postgres","PORT":info.port})
        else:env["APP_MATRIXONE_URL"]=make_url(url).set(drivername="matrixone").render_as_string(hide_password=False)
        for phase in ("warm","cold"):
            subprocess.run([sys.executable,root/"bench"/(project+"_case.py"),phase],cwd=root,env=env,check=True,timeout=100)
    return json.loads(receipt.read_text())
