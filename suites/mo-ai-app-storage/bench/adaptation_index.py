"""Link each tested repository to its unmodified upstream revision, patch or integration and case."""
import csv
import hashlib
import json
from pathlib import Path
from project_catalog import names
from workload_metadata import SCOPES

root=Path(__file__).resolve().parents[1]
base=root.parent
patches={}
for folder in (base/"results/app-patches",root/"results/app-patches"):
    patches.update({p.stem.lower():p for p in folder.glob("*.patch")})
patches["memos"]=base/"results/memos-main-export/memos.patch"
aliases={"oneapi":"one-api","minds":"mindshub-anton","mindshub":"mindshub-anton","labelstudio":"label-studio",
         "toolkit":"agent-service-toolkit","aichat":"ai-chatbot","adk":"adk-python","mlflow":"mlflow-3.7",
         "openai":"openai-agents-python","dashboard":"optuna-dashboard","llama":"llama-index","graph":"langgraph","basic":"basic-memory"}
catalog_code={"oneapi":"one-api-0.6.10","mindshub":"mindshub"}
with (base/"results/project-load-results.csv").open(encoding="utf-8-sig") as table:
    tested={r["GitHub 项目"].lower():r for r in csv.DictReader(table)}
rows=[]
for project,scope in sorted(SCOPES.items()):
    name=aliases.get(project,project)
    repo=names[catalog_code.get(project,name)]
    info=tested[repo.lower()]
    patch=patches.get(name.lower())
    if patch:
        kind={"kfp":"使用应用实验仓库，通过测试连接配置改接 MatrixOne","ragflow":"使用原生聊天仓库，通过上游测试连接配置改接 MatrixOne","oneapi":"使用已有 MySQL 存储路径，补丁将测试服务绑定到回环地址"}.get(project,"上游源码补丁")
        artifact="patches/"+("MemOS.patch" if project=="memos" else patch.name)
        digest=hashlib.sha256(patch.read_bytes()).hexdigest()
    elif project=="graph":
        kind="独立的 LangGraph 检查点适配器"
        artifact="bench/matrixone_graph.py"
        digest=hashlib.sha256((root/artifact).read_bytes()).hexdigest()
    else:
        kind="复用应用存储接口，通过连接配置、驱动或 ORM 方言适配"
        artifact=None
        digest=None
    rows.append(dict(project=repo,app_commit=info["应用提交"],upstream=f"https://github.com/{repo}/tree/{info['应用提交']}",
                     integration=kind,artifact=artifact,sha256=digest,workload_scope=scope))
lock_proofs={}
for receipt in sorted((root/"results/dependency-lock-patches").glob("*.json")):
    report=json.loads(receipt.read_text())
    if not report.get("companion_patch"):continue
    candidate=receipt.with_name(report["companion_patch"])
    actual=hashlib.sha256(candidate.read_bytes()).hexdigest()
    assert actual==report["companion_patch_sha256"]
    lock_proofs.setdefault(report["project"].lower(),[]).append(dict(
        package_manager=report["package_manager"],artifact="patches/dependency-locks/"+candidate.name,
        sha256=actual,receipt=str(receipt.relative_to(root)),apply_after="primary source patch"))
    if report.get("locked_driver_application_check"):
        lock_proofs[report["project"].lower()][-1]["locked_driver_application_check"]=report["locked_driver_application_check"]
    if report["project"].lower()=="chatboxai/chatbox":
        proofs=sorted((root/"results").glob("sweep_chatbox_locked_driver_*/verified.json"))
        if proofs:
            retained=json.loads(proofs[-1].read_text())
            if retained["companion_patch_sha256"]==actual:
                lock_proofs[report["project"].lower()][-1]["locked_driver_test"]=str(proofs[-1].relative_to(root))
for row in rows:
    if row["project"].lower() in lock_proofs:row["dependency_lock_patches"]=lock_proofs[row["project"].lower()]
assert len(rows)==len({r["project"].lower() for r in rows})==100
temp=root/"results/100-project-adaptations.part"
temp.write_text(json.dumps(rows,ensure_ascii=False,indent=2))
temp.replace(root/"results/100-project-adaptations.json")
