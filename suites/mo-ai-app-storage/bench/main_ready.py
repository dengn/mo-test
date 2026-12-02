import json
import socket
import time
from pathlib import Path
import pymysql

root=Path(__file__).resolve().parents[1]
for _ in range(90):
    try:
        row=json.loads((root/"results/main-version.json").read_text())
        assert row["port"]==16001
        cmd=Path('/proc') / str(row["service_pid"]) / 'cmdline'
        assert cmd.read_bytes().split(b'\0')[0].decode()==row["binary"]
        with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",connect_timeout=2) as conn,conn.cursor() as c:
            c.execute("SELECT VERSION(), CURRENT_USER(), git_version(), build_version(), UNIX_TIMESTAMP(build_version())")
            version,user,server_git,server_build,epoch=c.fetchone()
            built_epoch=int(next(line.partition(":")[2].strip() for line in row["build_info"].splitlines() if line.strip().lower().startswith("buildtime:")))
            assert int(epoch)==built_epoch,(epoch,built_epoch)
            assert len(server_git)>=7 and row["commit"].startswith(server_git), (server_git,row["commit"])
            assert "matrixone" in version.lower()
        print(json.dumps(dict(sha=row["commit"],binary_sha256=row["binary_sha256"],port=16001,version=version,user=user,server_git_commit=server_git,server_build_timestamp=str(server_build),server_build_epoch=int(epoch))))
        break
    except (FileNotFoundError,AssertionError,OSError,pymysql.MySQLError):
        time.sleep(1)
else:
    raise SystemExit("main service readiness timed out")
