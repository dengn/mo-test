"""Find literal database migrations at pinned candidate project revisions."""
import concurrent.futures,csv,hashlib,json,re,urllib.request,urllib.parse
from pathlib import Path
root=Path(__file__).resolve().parents[1]
out=root/"results"
def fetch(url,limit):
    req=urllib.request.Request(url,headers={"User-Agent":"matrixone-ai-app-porting-study"})
    with urllib.request.urlopen(req,timeout=18) as rsp:return rsp.read(limit)
def inventory(row):
    repo,sha=row["project"],row["commit"]
    result=dict(project=repo,commit=sha,schemas=[])
    try:
        tree=json.loads(fetch(f"https://api.github.com/repos/{repo}/git/trees/{sha}?recursive=1",25_000_000))
        paths=[item["path"] for item in tree["tree"] if item["type"]=="blob" and 70<item.get("size",0)<450_000 and item["path"].lower().endswith(".sql") and not re.search(r"(?:^|/)(?:test[s]?|example[s]?|sample[s]?|benchmarks?|vendor|node_modules|fixtures?|docs?)/|(?:\.down|rollback)\.sql$",item["path"],re.I)]
        def rank(path):
            low=path.lower()
            return (-4*("schema" in low)-3*("init" in low)-2*("create" in low)-("baseline" in low),len(path.split("/")),path)
        for path in sorted(paths,key=rank)[:9]:
            try:raw=fetch(f"https://raw.githubusercontent.com/{repo}/{sha}/"+urllib.parse.quote(path,safe='/'),450_010)
            except OSError:continue
            decoded=raw.decode("utf-8",errors="replace")
            if re.search(r"(?i)CREATE\s+TABLE\s+",decoded) is None:continue
            sha256=hashlib.sha256(raw).hexdigest()
            directory=out/"pinned-schemas";directory.mkdir(exist_ok=True)
            (directory/(sha256+".sql")).write_bytes(raw)
            result["schemas"].append(dict(path=path,sha256=sha256,source=f"https://github.com/{repo}/blob/{sha}/{path}"))
            if len(result["schemas"])>=3:break
    except Exception as e:result["error"]=str(e)
    return result
if __name__=="__main__":
    rows=list(csv.DictReader((root.parent/"results/github-app-candidates.csv").open()))
    with concurrent.futures.ThreadPoolExecutor(4) as pool,(out/"pinned-schema-inventory.jsonl").open("x") as logfile:
        for result in pool.map(inventory,rows):logfile.write(json.dumps(result)+"\n");logfile.flush()
