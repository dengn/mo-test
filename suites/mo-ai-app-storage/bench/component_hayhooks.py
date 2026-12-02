import contextlib,json,os,subprocess,sys,tempfile,time
from pathlib import Path
from sqlalchemy.engine import make_url
REFERENCE_BACKEND="redis"
async def exercise(url,out,kind):
    """Hayhooks' durable execution contract performs idempotent submission, fenced claim, bounded chunk retention and completion. Independent clients verify public/private payload visibility and terminal results on the project's Redis store and MatrixOne."""
    root=Path(__file__).resolve().parents[1];env=dict(os.environ)
    receipt=out/(kind+"-execution.json")
    with contextlib.ExitStack() as ctx:
        if kind=="redis":
            import redislite,redis
            sock=Path(ctx.enter_context(tempfile.TemporaryDirectory(prefix="hay-red-")))/"r.sock"
            program=Path(redislite.__file__).parent/"bin/redis-server"
            proc=subprocess.Popen([program,"--port","0","--unixsocket",sock,"--unixsocketperm","700","--dir",out,"--save","","--appendonly","no"],stdout=ctx.enter_context((out/"redis-server.log").open("w")),stderr=subprocess.STDOUT)
            def stop():
                proc.terminate();proc.wait(timeout=15)
            ctx.callback(stop)
            client=redis.Redis(unix_socket_path=str(sock));ctx.callback(client.close)
            for _ in range(100):
                try:
                    if client.ping():break
                except redis.ConnectionError:time.sleep(.05)
            env["APP_REDIS_SOCKET"]=str(sock)
        else:env["APP_MATRIXONE_URL"]=make_url(url).set(drivername="matrixone").render_as_string(hide_password=False)
        for phase in ("warm","cold"):
            subprocess.run([sys.executable,root/"bench/hayhooks_case.py",phase,receipt],env=env,cwd=root,timeout=120,check=True)
    return json.loads(receipt.read_text())
