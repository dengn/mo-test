"""Record public GitHub project and database evidence for selecting future trials."""
import concurrent.futures
import json
import re
import urllib.request
from pathlib import Path

# Projects with deployable AI services, assistants, retrieval, observability or training apps.
REPOS = """
langgenius/dify open-webui/open-webui Mintplex-Labs/anything-llm lobehub/lobehub
langflow-ai/langflow FlowiseAI/Flowise danny-avila/LibreChat menloresearch/jan
hiyouga/LLaMA-Factory openclaw/openclaw NousResearch/hermes-agent
microsoft/TaskWeaver mem0ai/mem0 zepai/graphiti topoteretes/cognee
MemTensor/MemOS HKUDS/DeepTutor HKUDS/LightRAG infiniflow/ragflow
Tencent/WeKnora deepset-ai/haystack run-llama/llama_index
QuivrHQ/quivr SciPhi-AI/R2R onyx-dot-app/onyx MindsDB/mindsdb
eosphoros-ai/DB-GPT WrenAI/wren-engine Canner/WrenAI
vanna-ai/vanna sinaptik-ai/pandas-ai Dataherald/dataherald
langfuse/langfuse Arize-ai/phoenix comet-ml/opik mlflow/mlflow
optuna/optuna optuna/optuna-dashboard wandb/weave aimhubio/aim
clearml/clearml-server iterative/studio Label-Stud.io/label-studio HumanSignal/label-studio
argilla-io/argilla doccano/doccano heartexlabs/label-studio fiftyone-voxel51/fiftyone
voxel51/fiftyone cvat-ai/cvat bentoml/OpenLLM zenml-io/zenml
kubeflow/katib kubeflow/pipelines DataTalksClub/rag-zoomcamp
BerriAI/litellm Portkey-AI/gateway Helicone/helicone promptfoo/promptfoo
openlit/openlit traceloop/openllmetry Agenta-AI/agenta
Latitude-dev/latitude Humanloop/humanloop-python langwatch/langwatch
confident-ai/deepeval truera/trulens evidentlyai/evidently
explodinggradients/ragas openai/openai-agents-python crewAIInc/crewAI
microsoft/autogen letta-ai/letta agno-agi/agno AgentOps-AI/agentops
Significant-Gravitas/AutoGPT OpenHands/OpenHands OpenInterpreter/open-interpreter
ItzCrazyKns/Perplexica stanford-oval/storm Khoj-ai/khoj
assafelovic/gpt-researcher huggingface/chat-ui
zylon-ai/private-gpt imartinez/privateGPT
kotaemon/kotaemon Cinnamon/kotaemon Future-House/paper-qa
stanfordnlp/dspy princeton-nlp/SWE-agent SWE-agent/SWE-agent
thedotmack/claude-mem Chanzhaoyu/chatgpt-web bin-Huang/chatbox
ChatGPTNextWeb/NextChat yidadaa/ChatGPT-Next-Web
labring/FastGPT 1Panel-dev/MaxKB Casibase/casibase logspace-ai/langflow
modelspecs/bisheng dataelement/bisheng langbot-app/LangBot
AstrBotDevs/AstrBot MaiM-with-u/MaiBot rockbenben/ChatGPT-Shortcut
chatchat-space/Langchain-Chatchat chatchat-space/Langchain-ChatGLM
zilliztech/GPTCache deepset-ai/hayhooks milvus-io/bootcamp
ollama-webui/ollama-webui browser-use/web-ui
All-Hands-AI/OpenHands superduper-io/superduper
OpenBMB/ChatDev OpenBMB/XAgent TransformerOptimus/SuperAGI
geekan/MetaGPT reworkd/AgentGPT joshpxyne/gpt-migrate
binary-husky/gpt_academic smol-ai/developer
OpenSPG/KAG OpenSPG/openspg neo4j-labs/llm-graph-builder
getzep/zep getzep/graphiti OpenBB-finance/OpenBB
microsoft/promptflow dagster-io/dagster OpenPipe/OpenPipe
pathwaycom/llm-app streamlit/example-app-langchain-rag
langchain-ai/open_deep_research langchain-ai/langgraph
n8n-io/n8n activepieces/activepieces langchain-ai/agent-chat-ui
datalab-to/marker open-metadata/OpenMetadata getredash/redash
""".split()

def read(url):
    req = urllib.request.Request(url,headers={"User-Agent":"matrixone-local-app-trials","Accept":"application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()

def inspect(repo):
    try:
        meta = json.loads(read("https://api.github.com/repos/" + repo))
        full = meta["full_name"]
        branch = meta["default_branch"]
        license_id = (meta.get("license") or {}).get("spdx_id")
        result = dict(repository=full, url=meta["html_url"], branch=branch, license=license_id,
                      archived=meta["archived"], description=meta["description"])
        for filename in ("README.md","README.rst","README.MD"):
            url = f"https://raw.githubusercontent.com/{full}/{branch}/{filename}"
            try:
                body = read(url).decode(errors="replace")
            except OSError:
                continue
            result.update(readme=url, database_mentions=sorted(set(re.findall(
                r"(?i)\b(?:sqlite|postgresql|postgres|mysql|mariadb|mongodb|redis|neo4j|qdrant|milvus|chromadb|sqlalchemy|clickhouse|duckdb|weaviate|pgvector)\b",body.lower()))))
            break
        return result
    except (OSError, ValueError, KeyError) as exc:
        return dict(query=repo,error=str(exc))

if __name__ == "__main__":
    out=Path("/workspace/mo-ai-dec/results/github-discovery.jsonl")
    with out.open("x") as f, concurrent.futures.ThreadPoolExecutor(4) as pool:
        for rec in pool.map(inspect,dict.fromkeys(REPOS)):
            f.write(json.dumps(rec,ensure_ascii=False)+"\n"); f.flush()
