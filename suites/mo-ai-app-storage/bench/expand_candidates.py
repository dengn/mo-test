"""Search additional public repositories, then verify license, pinned sources and DB manifests."""
import concurrent.futures
import json
import runpy
import urllib.parse
import urllib.request
from pathlib import Path
import time

root=Path(__file__).resolve().parents[1]
results=root/"results"
existing={r["repository"].lower() for line in (results/"github-pinned-candidates.jsonl").open() if "repository" in (r:=json.loads(line))}
from filter_candidates import evidence

queries=["chatbot sqlite in:readme stars:>100","rag postgresql in:readme stars:>150",
         "llm mysql in:readme stars:>150","AI assistant mongodb in:readme stars:>100",
         "LLM observability in:readme clickhouse stars:>30","RAG postgres in:readme stars:>100","AI chatbot sqlite in:readme stars:20..300"]
more={}
for q in queries:
    params=urllib.parse.urlencode({"q":q+" archived:false fork:false","per_page":80,"sort":"stars"})
    request=urllib.request.Request("https://api.github.com/search/repositories?"+params,headers={"User-Agent":"matrixone-local-apps"})
    try:
        with urllib.request.urlopen(request,timeout=30) as f: hits=json.load(f)["items"]
    except (ValueError,OSError) as e:
        print(str(e),flush=True)
        continue
    for h in hits:
        name=h["full_name"]; license_id=(h.get("license") or {}).get("spdx_id")
        if name.lower() in existing or not license_id or license_id=="NOASSERTION": continue
        desc=h.get("description") or ""
        if not any(marker in (desc+" "+name).lower() for marker in (" ai","ai-","llm","agent","chat","retrieval","language model","rag","大模型","智能","助手","知识库","memory","inference","inference server")): continue
        if any(x in name.lower() for x in ("awesome-","interview","cheatsheet","roadmap","papers","-list","for-beginners")):continue
        more[name]=dict(repository=name,url=h["html_url"],branch=h["default_branch"],description=desc,license=license_id,archived=h["archived"],source_query=q)
    time.sleep(2)
with (results/"github-additional-candidates.jsonl").open("x") as f,concurrent.futures.ThreadPoolExecutor(4) as pool:
    for r in pool.map(evidence,more.values()):
        f.write(json.dumps(r,ensure_ascii=False)+"\n");f.flush()
