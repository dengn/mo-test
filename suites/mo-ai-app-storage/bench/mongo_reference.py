"""Ephemeral loopback MongoDB for comparison with an application's original API."""
from contextlib import contextmanager
from pathlib import Path
import json,socket,subprocess,tempfile,time

@contextmanager
def reference(out):
    root=Path(__file__).resolve().parents[1]
    release="mongodb-linux-x86_64-debian12-7.0.14"
    executable=root.parent/"cache/mongo-reference"/release/"bin/mongod"
    with tempfile.TemporaryDirectory(dir=out,prefix="mongo-reference-") as scratch:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
        args=[executable,"--dbpath",scratch,"--bind_ip","127.0.0.1","--port",str(port),"--nounixsocket","--wiredTigerCacheSizeGB","0.25","--setParameter","diagnosticDataCollectionEnabled=false"]
        with (out/"reference-mongodb.log").open("w") as f:
            server=subprocess.Popen(args,stdout=f,stderr=f)
            try:
                deadline=time.monotonic()+35
                while time.monotonic()<deadline:
                    if server.poll() is not None:raise RuntimeError("MongoDB exited during startup")
                    try:
                        with socket.create_connection(("127.0.0.1",port),timeout=.3):break
                    except OSError:time.sleep(.1)
                else:raise TimeoutError("MongoDB readiness")
                yield f"mongodb://127.0.0.1:{port}/application"
            finally:
                if server.poll() is None:
                    server.terminate()
                    try:server.wait(25)
                    except subprocess.TimeoutExpired:
                        server.kill()
                        server.wait()
        (out/"reference-mongodb-version.json").write_text(json.dumps({"release":release,"sha256_archive":(executable.parents[2]/(release+".tgz.sha256")).read_text().split()[0]}))
