import contextlib,json,os,subprocess,sys
from pathlib import Path
from sqlalchemy.engine import make_url
REFERENCE_BACKEND="postgres"

async def exercise(url,out,kind):
    """CVAT organization invitations admit an annotator once and preserve the original joining date and a second organization's pending invitation, using actual application models on PostgreSQL and MatrixOne."""
    root=Path(__file__).resolve().parents[1]
    receipt=out/(kind+"-invitations.json")
    env=dict(os.environ,CVAT_RECEIPT=str(receipt))
    with contextlib.ExitStack() as stack:
        if kind=="postgres":
            os.environ["XDG_RUNTIME_DIR"]=str(out)
            from pgserver import get_server
            server=get_server(out/"pg-ref",cleanup_mode="stop")
            stack.callback(server.cleanup)
            info=server.get_postmaster_info()
            env["CVAT_REFERENCE_DB"]=json.dumps({"ENGINE":"django.db.backends.postgresql","HOST":str(info.socket_dir),"NAME":"postgres","USER":"postgres","PORT":info.port})
        else:env["CVAT_MATRIXONE_URL"]=make_url(url).set(drivername="matrixone").render_as_string(hide_password=False)
        for phase in ("warm","cold"):
            subprocess.run([sys.executable,root/"bench/cvat_case.py",phase],env=env,check=True,timeout=120)
    return json.loads(receipt.read_text())
