"""Retire the benchmark-owned service only after its evidence archive passes integrity checks."""
import hashlib,json,os,signal,sys,time,zipfile,select,socket
from pathlib import Path
import pymysql
previous=Path(sys.argv[1]).resolve()
proof=json.loads((previous/"results/main-version.json").read_text())
exe=Path(proof["binary"]).resolve()
pid=proof["service_pid"]
assert previous in exe.parents
archive=previous/("matrixone-main-"+proof["commit"][:8]+"-results.zip")
with zipfile.ZipFile(archive) as zipfile_:
    manifest=json.loads(zipfile_.read("manifest-sha256.json"))
    assert all(hashlib.sha256(zipfile_.read(k)).hexdigest()==v for k,v in manifest.items())
assert Path(proof["data_directory"]).is_relative_to(previous)
with exe.open("rb") as binary:assert hashlib.file_digest(binary,"sha256").hexdigest()==proof["binary_sha256"]
def endpoint_closed():
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1",proof["port"]))==111
try:fd=os.pidfd_open(pid)
except ProcessLookupError:
    if not endpoint_closed():raise RuntimeError("Recorded service exited but listener is in use")
    print("Service previously exited; verified archive, binary and closed loopback listener")
    sys.exit(0)
ready=select.poll();ready.register(fd,select.POLLIN)
if ready.poll(0):
    assert endpoint_closed(),"Recorded PID exited; port is in use"
    print("Verified previously retired service and inactive loopback listener",proof["commit"])
    os.close(fd);sys.exit(0)
raw=(Path("/proc")/str(pid)/"cmdline").read_bytes().split(b"\0")
assert Path(os.fsdecode(raw[0])).resolve()==exe
assert raw[1:3]==[b"-launch", b"etc/launch/launch.toml"]
with pymysql.connect(host="127.0.0.1",port=proof["port"],user="root",password="111") as conn,conn.cursor() as c:
    c.execute("SELECT VERSION()");assert "matrixone" in c.fetchone()[0].lower()
    c.execute("SHOW PROCESSLIST");processes=c.fetchall()
    print("SQL session count before clean shutdown",len(processes),flush=True)
signal.pidfd_send_signal(fd,signal.SIGTERM)
if not ready.poll(90000):raise RuntimeError("Previous service is still running after graceful shutdown request")
if not endpoint_closed():raise RuntimeError("Previous listener is still in use")
os.close(fd)
print("Closed verified archive",archive,"and stopped previous binary",proof["commit"],flush=True)
