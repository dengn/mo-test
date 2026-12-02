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
            c.execute("SELECT VERSION(), CURRENT_USER()")
            version,user=c.fetchone()
            assert "matrixone" in version.lower()
        print(json.dumps(dict(sha=row["commit"],binary_sha256=row["binary_sha256"],port=16001,version=version,user=user)))
        break
    except (FileNotFoundError,AssertionError,OSError,pymysql.MySQLError):
        time.sleep(1)
else:
    raise SystemExit("main service readiness timed out")
