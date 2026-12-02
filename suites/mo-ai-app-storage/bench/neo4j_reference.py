from contextlib import contextmanager
from pathlib import Path
import json,os,signal,socket,subprocess,tempfile,time

@contextmanager
def reference(out):
    from neo4j import GraphDatabase
    root=Path(__file__).resolve().parents[1]
    release="neo4j-community-5.26.0"
    home=root.parent/"cache/neo4j-reference"/release
    with tempfile.TemporaryDirectory(dir=out,prefix="graph-reference-") as temp:
        work=Path(temp)
        conf=work/"conf"
        conf.mkdir()
        with socket.socket() as probe:
            probe.bind(("127.0.0.1",0));port=probe.getsockname()[1]
        uri=f"bolt://127.0.0.1:{port}"
        settings={"server.default_listen_address":"127.0.0.1","server.bolt.enabled":"true","server.bolt.listen_address":f"127.0.0.1:{port}",
          "server.bolt.advertised_address":f"127.0.0.1:{port}","server.http.enabled":"false","server.https.enabled":"false",
          "dbms.usage_report.enabled":"false","dbms.security.auth_enabled":"false","server.memory.heap.initial_size":"128m","server.memory.heap.max_size":"256m",
          "server.memory.pagecache.size":"40m","server.jvm.additional":"-XX:ActiveProcessorCount=2",
          **{f"server.directories.{k}":str(work/k) for k in ("data","logs","run","import")}}
        (conf/"neo4j.conf").write_text("".join(k+"="+v+"\n" for k,v in settings.items()))
        with (out/"reference-neo4j.log").open("w") as log:
            proc=subprocess.Popen([home/"bin/neo4j","console"],env=dict(os.environ,NEO4J_CONF=str(conf),NEO4J_HOME=str(home)),stdout=log,stderr=log,start_new_session=True)
            try:
                due=time.monotonic()+90
                with GraphDatabase.driver(uri,auth=("neo4j","local-only"),connection_timeout=1) as driver:
                    while True:
                        if proc.poll() is not None:raise RuntimeError("Neo4j exited during startup")
                        try:
                            with driver.session() as session:
                                version=session.run("CALL dbms.components() YIELD versions RETURN versions[0] AS v").single()["v"]
                            break
                        except Exception:
                            if time.monotonic()>=due:raise
                            time.sleep(.6)
                assert version=="5.26.0",version
                (out/"reference-neo4j-version.json").write_text(json.dumps({"version":version,"archive_sha256":(home.parent/(release+"-unix.tar.gz.sha256")).read_text().strip()}))
                yield uri
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid,signal.SIGTERM)
                    try:proc.wait(30)
                    except subprocess.TimeoutExpired:
                        os.killpg(proc.pid,signal.SIGKILL);proc.wait()
