import csv,json,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[1]
out=root/"results"
tag_sha=json.loads((out/"main-live-verified.json").read_text())["sha"]
tag=tag_sha[:8]
names={"memos":"MemTensor/MemOS","optuna":"optuna/optuna","optuna-dashboard":"optuna/optuna-dashboard","mlflow-3.7":"mlflow/mlflow","openai-agents-python":"openai/openai-agents-python","adk-python":"google/adk-python","chatterbot":"gunthercox/ChatterBot","qlib":"microsoft/qlib","agno":"agno-agi/agno","lightrag":"HKUDS/LightRAG","one-api-0.6.10":"songquanpeng/one-api","llama-index":"run-llama/llama_index","langgraph":"langchain-ai/langgraph","basic-memory":"basicmachines-co/basic-memory","aichat":"alfredfrancis/ai-chatbot-framework","ai-chatbot":"alfredfrancis/ai-chatbot-framework","langroid":"langroid/langroid","superagi":"TransformerOptimus/SuperAGI","evidently":"evidentlyai/evidently","katib":"kubeflow/katib","superagentx":"superagentxai/superagentx","sag":"Zleap-AI/SAG","tracely":"Jwuthri/Tracely-ai","mem0":"mem0ai/mem0","graphiti":"getzep/graphiti","ragflow":"infiniflow/ragflow","langflow":"langflow-ai/langflow","langbot":"langbot-app/LangBot","streamer":"PeterH0323/Streamer-Sales","raggenie":"sirocco-ventures/raggenie","pyspur":"PySpur-Dev/pyspur","clawith":"dataelement/Clawith"}
names.update({"weave":"wandb/weave","label-studio":"HumanSignal/label-studio","labelstudio":"HumanSignal/label-studio","toolkit":"JoshuaC215/agent-service-toolkit","astrbot":"AstrBotDevs/AstrBot","cognee":"topoteretes/cognee","vane":"ItzCrazyKns/Vane","crewai":"crewAIInc/crewAI","deeptutor":"HKUDS/DeepTutor","hermesagent":"NousResearch/hermes-agent","deepeval":"confident-ai/deepeval","dspy":"stanfordnlp/dspy","zenml":"zenml-io/zenml","bisheng":"dataelement/bisheng","agent-service-toolkit":"JoshuaC215/agent-service-toolkit","anythingllm":"Mintplex-Labs/anything-llm","xagent":"OpenBMB/XAgent","kfp":"kubeflow/pipelines"})
names.update({"semantica":"semantica-agi/semantica","memoryforge":"hellangleZ/Agent-MemoryForge","privategpt":"zylon-ai/private-gpt","shoppinggpt":"Hoanganhvu123/ShoppingGPT"})
names.update({"maibot":"Mai-with-u/MaiBot"})
names.update({"gptresearcher":"assafelovic/gpt-researcher","paperqa":"Future-House/paper-qa"})
names.update({"openlit":"openlit/openlit"})
names.update({"lumina":"Bino5150/lumina"})
names.update({"streamlitrag":"streamlit/example-app-langchain-rag","enclave":"yuanzui0728/Enclave","storm":"stanford-oval/storm"})
names.update({"claudemem":"thedotmack/claude-mem"})
names.update({"ogam":"off-grid-ai/OGAM","cvat":"cvat-ai/cvat","opensre":"Tracer-Cloud/opensre","langwatch":"langwatch/langwatch","chatbox":"chatboxai/chatbox","archon":"coleam00/Archon","xsafeclaw":"XSafeAI/XSafeClaw","honcho":"plastic-labs/honcho","documentai":"GanymedeNil/document.ai","mindshub":"mindsdb/mindshub","holmesgpt":"HolmesGPT/holmesgpt","agentsbuilder":"CatchTheTornado/open-agents-builder","dbgpt":"eosphoros-ai/DB-GPT","pezzo":"pezzolabs/pezzo","langtrace":"Scale3-Labs/langtrace","gruai":"andrew-yangy/gru-ai","serviette":"pathwaycom/serviette","octop":"TencentCloud/Octop","besser":"BESSER-PEARL/BESSER","metagpt":"FoundationAgents/MetaGPT"})
probes={"memos":f"memos_dec_pressure_{tag}/recovery.json","optuna":f"optuna_main_pressure_{tag}/cold.json","lightrag":f"rag_main_pressure_{tag}/cold.json","one-api-0.6.10":f"oneapi_sweep_{tag}/persisted.json"}
for name in ("honcho","holmesgpt","dbgpt","serviette","mindshub","astrbot","lumina","memoryforge","semantica","octop","besser","bisheng","metagpt"):probes[name]=f"sweep_{name}_{tag}/readback.json"
probes["katib"]=f"steady_katib_{tag}/readback.json"
for key,stem in {"optuna-dashboard":"dashboard","mlflow-3.7":"mlflow","openai-agents-python":"openai","adk-python":"adk","chatterbot":"chatterbot","agno":"agno","qlib":"qlib","llama-index":"llama","langgraph":"graph","basic-memory":"basic","superagi":"superagi"}.items():
    probes[key]=f"sweep_{stem}_{tag}/readback.json"
current=json.loads((out/"current-status.json").read_text())
catalog=list(csv.DictReader((root.parent/"results/github-app-candidates.csv").open()))
ddlfile=out/'native-schema-probes.jsonl'
ddlmap={r['project'].lower():r for r in map(json.loads,ddlfile.read_text().splitlines())} if ddlfile.exists() else {}
verified={names[n].lower():(n,r) for n,r in current['functional_projects'].items() if n in names}
rows=[]
for entry in catalog:
    repo=entry["project"].lower();n,r=verified.get(repo,(None,{}));sweep=probes.get(n)
    if sweep and not (out/sweep).is_file():
        alternate=sweep.replace("sweep_","sweep_capacity_",1)
        sweep=alternate if alternate!=sweep and (out/alternate).is_file() else None
    lifecycle=None
    for p in out.glob("lifecycle_*/summary.json"):
        v=json.loads(p.read_text()); key={"llama":"llama-index","basic":"basic-memory","graph":"langgraph"}.get(v["project"],v["project"])
        if v["total"]>0 and v["sha"]==tag_sha and key in names and names[key].lower()==repo:lifecycle=str(p.relative_to(out))
    ddl=ddlmap.get(repo,{}).get("tables",[])
    rows.append([entry["project"],entry["commit"],r.get("commit",""),r.get("scope",""),r.get("proof",""),sweep or "",lifecycle or "",sum(t["created"] for t in ddl),len(ddl)])
with (out/'100-project-coverage.csv').open('w') as f:
    w=csv.writer(f);w.writerow(["project","candidate_commit","tested_app_commit","verified_feature","functional_proof","pressure_readback","lifecycle_pressure","isolated_schema_creates","isolated_schema_attempts"]);w.writerows(rows)
totals=dict(candidate_projects=len(rows),application_functional=sum(bool(r[4]) for r in rows),application_pressure_with_readback=sum(bool(r[5] or r[6]) for r in rows),isolated_ddl_projects=sum(bool(r[7]) for r in rows),isolated_ddl_tables=sum(r[7] for r in rows))
assert totals["application_functional"]==current["functional_project_count"]
(out/'counts.json').write_text(json.dumps(totals,indent=2));print(json.dumps(totals))
