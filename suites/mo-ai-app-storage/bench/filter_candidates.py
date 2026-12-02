"""Keep first-party manifest evidence separate from license and README mentions."""
import concurrent.futures
import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

root=Path(__file__).resolve().parents[1]
results=root/"results"
files=["compose.yaml","docker-compose.yml","docker/docker-compose.yaml","docker/docker-compose.yml","docker-compose.yaml",
       "pyproject.toml","package.json","requirements.txt","go.mod"]
pattern=re.compile(r'(?i)(?<![a-z])(?:sqlalchemy|postgres(?:ql)?|psycopg[23]?|asyncpg|pymysql|mysql2?|sqlite3?|better-sqlite3|prisma|drizzle-orm|mongodb|motor|redis|pgvector|clickhouse|milvus|qdrant|neo4j|duckdb|weaviate|chromadb|rdbstorage)(?![a-z])')
repos={r["repository"]:r for line in (results/"github-discovery.jsonl").open() if "repository" in (r:=json.loads(line))}
def read(url):
    request=urllib.request.Request(url,headers={"User-Agent":"matrixone-ai-candidate-audit"})
    with urllib.request.urlopen(request,timeout=12) as response:
        return response.read(2*1024*1024)
def evidence(rec):
    rec=rec.copy()
    try:
        url=f"https://api.github.com/repos/{rec['repository']}/commits/{urllib.parse.quote(rec['branch'],safe='')}"
        commit=json.loads(read(url))["sha"]
    except (OSError,ValueError,KeyError) as e:
        rec["revision_error"]=str(e)
        return rec
    rec["commit"]=commit
    for path in files:
        url=f"https://raw.githubusercontent.com/{rec['repository']}/{commit}/{path}"
        try: blob=read(url)
        except OSError: continue
        matches=[(i,line.strip()[:280]) for i,line in enumerate(blob.decode(errors="replace").splitlines(),1) if pattern.search(line)]
        if matches:
            rec["manifest"]={"path":path,"url":url,"sha256":hashlib.sha256(blob).hexdigest(),"examples":matches[:5]}
            break
    return rec

if __name__=="__main__":
    with concurrent.futures.ThreadPoolExecutor(5) as pool,(results/"github-pinned-candidates.jsonl").open("x") as f:
        for r in pool.map(evidence,repos.values()):
            f.write(json.dumps(r,ensure_ascii=False)+"\n");f.flush()
