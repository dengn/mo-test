"""Record the storage operation and retain the exact benchmark sources used by each run."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile

SCOPES = {
    "adk":"创建会话和事件，读取会话状态", "openai":"会话追加及读取消息", "agno":"写入和检索 Agent 会话",
    "chatterbot":"新增对话语句，检索已训练的匹配回答", "dashboard":"通过 Dashboard HTTP 接口创建和读取研究",
    "mlflow":"新建并结束运行，记录指标和参数，再读回运行", "qlib":"实验记录及其持久化字段",
    "llama":"写入和检索聊天记录", "graph":"执行状态图并重新加载检查点", "basic":"知识项目仓库写入和查询",
    "superagi":"Agent 执行记录与执行消息", "memos":"注册用户、创建并查询其记忆立方体",
    "oneapi":"通过 HTTP 网关创建并搜索令牌", "lightrag":"写入向量，按 ID 查询并核对种子向量的近邻",
    "optuna":"创建试验、参数和中间值，查询已完成试验",
    "katib":"写入和检索训练测量值", "kfp":"创建和读取流水线实验", "ragflow":"创建和读取聊天会话",
    "openfang":"Agent 内存键值接口", "openagent":"通过 Agent 应用的收藏仓库保存并读取收藏条目", "geoflow":"Laravel AI 对话仓库",
    "clawith":"写入并读取结构化系统设置", "tracely":"保存用户对话，列出并读取消息",
    "hermesagent":"保存并加载 CLI 会话目标", "futureagi":"记录并检索指标提示词验证缓存",
    "maxkb":"保存并查询应用长期记忆", "khoj":"创建并查询搜索索引进程锁",
    "mem0":"通过记忆历史组件保存会话消息并检索最近消息", "dspy":"写入并读取模型请求缓存，禁用内存层",
    "weave":"通过追踪缓存工厂写入和读取响应，内存缓存容量设为零",
    "deepeval":"写入并重载含测试用例的评估运行", "crewai":"写入和重载 Flow 状态",
    "zenml":"创建并检索部署标签", "xagent":"写入和查询运行记录", "raggenie":"保存和检索聊天回答",
    "quivr":"检索配置搜索试验", "langbot":"写入和读取 Agent 运行状态", "langflow":"保存和检索聊天消息",
    "superagentx":"工作流跟踪存储", "hayhooks":"写入和查询持久执行记录", "toolkit":"保存和重载短期记忆检查点",
    "cognee":"创建并按用户读取数据集", "documentai":"首次查询并再次检查限流，重复查询也更新计数",
    "langroid":"使用 SQLChatAgent 工具插入和读取合成评估结果", "pyspur":"使用应用模型创建输出文件记录，通过应用路由读取",
    "superduper":"写入预测表并按 ID 读取", "shoppinggpt":"通过适配中新增的商品目录导入接口提交写入，使用上游商品搜索数据加载器查询并核对",
    "streamer":"创建并按所有者查询商品", "xsafeclaw":"通过同步服务导入合成消息，通过消息接口读取",
    "sag":"通过注册服务创建用户，读取用户资料", "graphiti":"持久化摄取提交并读取已保存的增量",
    "privategpt":"写入并检索技能仓库", "labelstudio":"使用应用项目、任务及标注模型", "cvat":"创建组织邀请并读取成员关系",
    "octop":"创建和检索技能包", "metagpt":"保存和检索技能文档，核对正文、元数据、最近邻 ID 和平方 L2 距离", "besser":"创建生成任务、追加 SSE 并恢复结果",
    "bisheng":"创建并查询聊天项目", "honcho":"向量记录写入及查询", "serviette":"通过索引器回调写入 32 维文档分块，按余弦相似度检索，重连逐文档核对正文、元数据和完整向量",
    "dbgpt":"写入会话历史并查询", "holmesgpt":"保存并重新加载离线测试凭据", "mindshub":"写入和查询 Agent 调度消息",
    "deeptutor":"记录章节学习奖励并查询", "everos":"持久化和检索记忆反思报告", "evidently":"写入监测项目和评估快照及指标数据点，按标签、元数据与时间筛选并回读指标序列",
    "kag":"写入和恢复图任务检查点", "llmgraphbuilder":"写入并读取聊天历史", "maibot":"应用注册表读写",
    "aichat":"应用配置和项目记录", "opensre":"处理并查询合成事件 ID", "astrbot":"写入和读取用户偏好",
    "lumina":"写入和查询幂等记录", "memoryforge":"记录令牌用量并查询月度统计", "semantica":"保存并读取结构化实体提取缓存",
    "paperqa":"通过 Docs 写入文本，检索文献片段和向量", "gptresearcher":"切分并索引研究文档，检索合成向量",
    "streamlitrag":"切分并索引文档，经应用入口查询相似片段", "storm":"索引带来源的文档，通过 VectorRM 检索引用及片段",
    "claudemem":"首次请求通过限流，重复请求返回 429 并更新计数", "gruai":"处理 Agent 任务事件并加载最近事件",
    "anythingllm":"创建并查询工作区记忆", "langtrace":"创建项目提示词样本，读取项目提示集统计",
    "pezzo":"发布并查询提示词环境版本", "openlit":"写入规则样本，清除应用缓存并加载实时规则",
    "vane":"写入及查询搜索会话消息", "enclave":"通过租户上下文写入和查询系统设置",
    "lmnr":"写入并查询项目自定义模型价格", "helicone":"创建并查询推理成本告警规则",
    "chatui":"写入并读取会话模型偏好和自定义提示词", "deplao":"追加、刷写并按插件列出工作流日志",
    "promptfoo":"创建合成摘要 trace 及 span，查询保存的追踪", "orkas":"写入 512 维文件片段，按路径回读并核对近邻",
    "openclaw":"启动并结算报告任务，通过运行日志核对状态、统计与周期", "chatbox":"保存并读取生成图像历史",
    "archon":"写入并列出工作流节点会话", "agentsbuilder":"保存并检索知识向量条目",
    "ogam":"创建和查询 RAG 文档成员记录", "librechat":"通过租户上下文添加并查询收藏工具",
    "langwatch":"创建并查询组织提示词标签",
}


def snapshot(project, folder, mode):
    bench = Path(__file__).resolve().parent
    archive = folder.parent / "workload-sources"
    archive.mkdir(exist_ok=True)
    inputs = [
        "app_sweep.py", "capacity_sweep.py", "component_sweeps.py", "more_adapters.py",
        "new_steady_apps.py", "node-steady-worker.ts", "native_workload_rpc.go", "katib_rpc.go",
        "kfp_rpc.go", "ragflow_rpc_test.go", "geoflow-steady.php", "resources.py", "load_environment.py",
        "workload_metadata.py", "cold_connections.py", "counter_recovery.py", "failed_payload_state.py", "payload_fixture.py", "measurement_window.py", "serial_clients.py",
    ]
    files = {bench / name for name in inputs} | set(bench.glob("*_steady.*"))
    def retain(data,suffix):
        dest = archive / (hashlib.sha256(data).hexdigest() + suffix)
        if not dest.exists():
            with tempfile.NamedTemporaryFile(dir=archive, delete=False) as tmp:
                tmp.write(data)
            Path(tmp.name).replace(dest)
        return str(dest.relative_to(folder.parent))
    suffixes={".py",".ts",".go",".php",".rs",".sh",".mjs",".cjs",".toml"}
    manifest={}
    contents={}
    for location in (bench,bench.parent.parent/"matrixone-sqlalchemy",bench.parent.parent/"matrixone-langchain"):
        for path in sorted(location.iterdir()):
            if path.suffix not in suffixes or not path.is_file():continue
            target=retain(path.read_bytes(),path.suffix)
            manifest[location.name+"/"+path.name]=target
            if path in files:contents[path.name]=target
    all_sources=retain(json.dumps(manifest,sort_keys=True,indent=2).encode(),".json")
    from project_catalog import FOUNDATION,names
    repo=names[FOUNDATION.get(project,project)]
    adaptations=json.loads((folder.parent/"100-project-adaptations.json").read_text())
    entry=next(row for row in adaptations if row["project"].lower()==repo.lower())
    (folder / "workload.json").write_text(json.dumps(
        dict(project=project, database=folder.name, mode=mode, scope=SCOPES[project], sources=contents,
             complete_source_manifest=all_sources,python_executable=sys.executable,python_version=sys.version,
             repository=repo,tested_app_commit=entry["app_commit"],adaptation_artifact=entry["artifact"],
             adaptation_sha256=entry["sha256"],adapter_patch_sha256=entry["sha256"] if (entry["artifact"] or "").endswith(".patch") else None),
        ensure_ascii=False, indent=2,
    ))
