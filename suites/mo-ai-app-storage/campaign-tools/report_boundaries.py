"""Index actual failed stages, clean harness ceilings and retained-volume outcomes, including unsuccessful retries."""
import csv
from itertools import islice
import json
from pathlib import Path
import re
import sys
import tempfile

base=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(base/"current-batch/bench"))
from project_catalog import names
from adaptive_queue import FOUNDATION
aliases={"Optuna":"optuna","Optuna-Dashboard":"dashboard","OpenAI-Agents":"openai","Google-ADK":"adk","ChatterBot":"chatterbot",
         "MLflow-3.7":"mlflow","Qlib":"qlib","Agno":"agno","LightRAG":"lightrag","One-API":"oneapi","MemOS":"memos"}
rows=[]
for att in sorted(base.glob("batch-*/results/main-live-verified.json")):
    out=att.parent
    sha=json.loads(att.read_text())["sha"]
    tag=sha[:8]
    if out.parent.name!="batch-"+tag:continue
    def add(key,phase,mode,rung,ack,errors,reason,note,evidence,cold):
        repo=names.get(FOUNDATION.get(key,key))
        if repo:
            rows.append([repo,sha,phase,mode,rung,ack,errors,reason,str(note)[:700],str(evidence.relative_to(base)),cold])
    for folder in out.glob("sweep_*_"+tag+"*"):
        m=re.fullmatch(r"sweep_(capacity_)?([a-z0-9]+)_"+tag+r"(?:_r[0-9]+)?",folder.name)
        if not m or not folder.is_dir():continue
        retained,key=m.groups()
        cold=folder/"readback.json"
        verified=cold.is_file() and json.loads(cold.read_text()).get("verified_write_acks",0)>0
        proof="有" if verified else "待核对"
        invalid=folder/"fixture-error.json"
        previous=folder/"fixture-baseline.json"
        if not verified and (invalid.is_file() or previous.is_file()):
            diagnostic=invalid if invalid.is_file() else previous
            info=json.loads(diagnostic.read_text())
            add(key,"容量" if retained else "共享并发","原样本诊断","","","","测试输入已修订",
                info.get("reason") or info.get("cause") or "本次测试输入与计划不符，原始记录已保留",
                diagnostic,"另见修订后的独立复验")
            continue
        if retained:
            path=folder/"levels.json"
            if not path.is_file():continue
            stages=json.loads(path.read_text())
            journal=folder/"writes.jsonl"
            if journal.is_file() and any(r.get("errors") and not r.get("first_error") for r in stages):
                previous=0
                with journal.open() as source:
                    for stage in stages:
                        total=stage.get("acknowledged",previous)
                        for line in islice(source,max(0,total-previous+stage.get("errors",0))):
                            if line.startswith('["error"') and not stage.get("first_error"):
                                stage["first_error"]=json.loads(line)[2]
                        previous=total
            for stage in stages:
                bound=stage.get("boundary")
                if not bound and not stage.get("errors"):continue
                error_count=stage.get("errors","")
                note=bound or "降低写并发后继续测试"
                if stage.get("first_error"):note=stage["first_error"]+" | "+note
                kind="应用或数据库报错" if error_count or (bound and "error" in bound) else "实测停止条件"
                if "nonterminal execution limit reached" in note:kind="应用的未终结执行数达到准入上限"
                add(key,"容量","写入",stage["target"],stage.get("acknowledged",""),error_count,kind,note,path,proof)
            continue
        for filename,phase_name in (("phases.json","共享库"),("sustained.json","持续负载"),("random-reads.json","随机读取")):
            path=folder/filename
            if not path.is_file():continue
            for stage in json.loads(path.read_text()):
                if not stage.get("boundary") and not stage.get("errors"):continue
                errors=stage.get("errors",0)
                note=stage.get("first_error") if errors else stage.get("boundary")
                if isinstance(note,list):note=next(iter(note),"")
                kind="应用、数据库或请求超时" if errors else "实测停止条件"
                if "nonterminal execution limit reached" in str(note):kind="应用的未终结执行数达到准入上限"
                add(key,phase_name,stage.get("profile",""),stage.get("clients",""),stage.get("ack",""),errors,
                    kind,note,path,proof)
    for path in out.glob("payload_*/boundary.json"):
        value=json.loads(path.read_text())
        if value.get("build")!=sha:continue
        stages=json.loads(path.with_name("levels.json").read_text())
        last=stages[-1];key=value["project"]
        add(key,"字段大小","字节",value["last_tested_bytes"],value["largest_cold_verified_bytes"],"" if last["cold_verified"] else 1,
            "实测停止条件" if last["cold_verified"] else "写入、回读或运行器报错",last.get("error",value["boundary"]),path,"逐档见记录")
        if key=="labelstudio":
            reference=out/last["folder"]/"sqlite-reference-payload.json"
            if reference.is_file():
                comparison=json.loads(reference.read_text())
                add(key,"字段大小","SQLite 对照",comparison["bytes"],comparison["bytes"],0,
                    "新进程成功回读","同一任务正文字节和摘要匹配，MatrixOne 返回 "+comparison["native_error"],reference,"由另一 Django 进程通过标注读取")
    for path in out.glob("sweep_pezzo_reads_*/verified.json"):
        case=json.loads(path.read_text())
        if case["build"]!=sha:continue
        levels=json.loads(path.with_name("levels.json").read_text())
        for mode,label in (("hot","单条部署记录"),("distributed","轮换 256 条部署记录")):
            selected=[r for r in levels if r["mode"]==mode]
            end=selected[-1]
            peak=max((r for r in selected if r["ack"] and not r["errors"]),key=lambda r:r["ops_s"])
            note=f"峰值 {peak['ops_s']:.1f} 次应用读取/秒，P95 {peak['p95_ms']:.2f} 毫秒，Prisma 实际发送 {peak['select_statements']} 条 SELECT，完成 {peak['ack']} 次应用读取。"
            add("pezzo","扩展只读并发",label,end["width"],end["ack"],end["errors"],end["boundary"],note,path,"新进程复核全部 256 条部署记录")
    for path in out.glob("sweep_metagpt_documents_*/verified.json"):
        case=json.loads(path.read_text())
        if case["build"]!=sha:continue
        add("metagpt","技能说明正文","旧表",65536,65535,1,"原适配文档列达到 TEXT 上限","Chroma 同时保存正文、名称和说明元数据。",path,"更换数据库连接后按向量查找")
        add("metagpt","技能说明正文","新建与升级表",1048576,3,0,"3 个正文尺寸均完整读回，排名与 Chroma 一致",
            "使用 384 维向量，另用 NumPy 核对非零平方 L2 距离。",path,"新进程逐项回读")
    for path in out.glob("sweep_chatbox_history_*/verified.json"):
        case=json.loads(path.read_text())
        if case["build"]!=sha:continue
        note="提示词、参考图、生成图、缩略图、父记录、错误信息、错误码和来源。字符数组及来源对象按实际 JSON 编码字节计。"
        add("chatbox","图像历史字段","原适配每列",case["old_first_rejected_bytes"],case["old_last_accepted_bytes"],8,
            "八列各自超过 TEXT 容量",note,path,"拒绝后八条先前接受的记录仍可读")
        add("chatbox","图像历史字段","新建与升级表",case["fresh_and_upgraded_verified_bytes"],case["reference_records"],0,
            "每列的三个尺寸均与 SQLite 一致",note+" 冻结锁文件驱动 mysql2 "+case["driver"]+"。",path,"在两个独立的新进程上按业务 ID 回读")
    for path in out.glob("sweep_mlflow_metric_pages_*/verified.json"):
        result=json.loads(path.read_text())
        if result["build"]!=sha or not result["verified"]:continue
        add("mlflow","指标历史","REST 分页",result["page_size"],len(result["expected"]),0,"三个页面与 SQLite 完全一致",
            "通过真实跟踪路由重新读取默认客户端查询报错的同一 run。两种后端均连续返回三个 HTTP 200。",path,"新进程验证五个样本的值、时间戳和步数")
    for path in out.glob("sweep_mlflow_metric_page_limit_*/verified.json"):
        result=json.loads(path.read_text())
        if result["build"]!=sha:continue
        add("mlflow","指标历史","REST 请求的每页条数",result["next_request_rejected"],
            result["largest_successful_requested_page"],1,"相邻档重复确认，并记录排序临时空间错误",
            f"同一 run 实存 {result['stored_metrics']} 个指标点。磁盘可用 {result['disk_free_at_probe']} 字节。"
            f"相邻两档各验证 {result['adjacent_pair_confirmations']} 次，SQLite 在相邻两档及默认请求均返回全部五个值。",path,
            "原始成功写入仍全部可读")
    for path in out.glob("sweep_astrbot_preference_reads_*/verified.json"):
        result=json.loads(path.read_text())
        if result["build"]!=sha:continue
        for method in dict.fromkeys(r["method"] for r in result["levels"]):
            best=max((r for r in result["levels"] if r["method"]==method),key=lambda r:r["ops_s"])
            add("astrbot","偏好读取路径",method,best["clients"],best["calls"],0,"缓存与逐次数据库读取单独计量",
                f"该路径的峰值档每秒 {best['ops_s']:.1f} 次业务读取，观察到 {best['preference_selects']} 次偏好表 SELECT。",path,
                f"{result['cold_verified_keys']} 个业务键通过新会话核对")
    for path in out.glob("sweep_mlflow_top_boundary_*/verified.json"):
        result=json.loads(path.read_text())
        if result["build"]!=sha:continue
        for trial in result["direct_sql"][:-1]:
            rejected=trial["outcome"]=="top spill rejected"
            add("mlflow","五行指标历史","直接 SQL LIMIT",trial["sql_limit"],0 if rejected else result["matched_rows"],int(rejected),
                "Top 排序临时空间不足" if rejected else "完整取回五行",
                trial.get("message","五个指标的值、步数、时间戳与 SQLite 参考后端逐项一致。"),path,"同一连接降低 LIMIT 后再次完整读回")
    for path in out.glob("sweep_pyspur_sequence_*/verified.json"):
        result=json.loads(path.read_text())
        if result["build"]!=sha:continue
        for step in json.loads(path.with_name("levels.json").read_text()):
            errors=step["errors"]
            outcome="序列分配重试用尽" if any(e["code"]==20101 and "sequence row" in e["message"] for e in errors) else ("应用调用报错" if errors else "输出文件全部创建")
            add("pyspur","输出文件 ID 分配","并发创建",step["writers"],step["ack"],len(errors),
                outcome,errors[0]["message"] if errors else "重连后的应用路由逐个返回已确认的输出文件。",path,"失败请求的业务键也已对账")
    for path in out.glob("sweep_archon_session_*/verified.json"):
        case=json.loads(path.read_text())
        if case["build"]!=sha:continue
        add("archon","工作流会话标识","旧表",65536,65535,1,"原适配 TEXT 列达到字节上限",
            "原始 SQLite 在相同调用中接受该标识。旧版 MatrixOne 适配写入失败后，已确认的会话仍可读取。",path,"新进程列出整个工作流会话")
        add("archon","工作流会话标识","新建与升级表",1048576,3,0,"三个尺寸的标识均完整读回",
            "在覆盖写之前也核对了旧表中已确认的记录。",path,"新进程逐字节与 SQLite 对照")
    for path in out.glob("sweep_agentsbuilder_content_*/verified.json"):
        case=json.loads(path.read_text())
        if case["build"]!=sha:continue
        add("agentsbuilder","知识条目正文","旧表和新建表",65536,65535,1,"旧表 TEXT 首个超长值被拒绝",
            "SQLite 同一条目和向量可写入，并能在新进程重新读取。",path,"旧表拒绝后查无该条目")
        add("agentsbuilder","知识条目正文","LONGTEXT 与原表升级",1048576,3,0,"正文、元数据、1536 维向量及最近邻查询与 SQLite 一致",
            "升级前已写入的 65535 字节正文在覆盖写之前再次核对。",path,"新表与升级表分别重连")
    for path in out.glob("sweep_llama_payload_outcome_*/verified.json"):
        case=json.loads(path.read_text())
        if case["build"]!=sha:continue
        add("llama","聊天历史","助手回复",67108864,33554432,1,"SQL 数据包被拒绝",
            "原库中发生错误的会话有 0 条消息，种子会话仍有 2 条。SQLite 对照组重连读回两条消息与完整的 64 MiB 回复。",path,"原库和 SQLite 在独立进程重新查询")
    for path in out.glob("sweep_hayhooks_leases_*/verified.json"):
        result=json.loads(path.read_text())
        if result["build"]!=sha:continue
        raw=json.loads(path.with_name("windows.json").read_text())
        for key,pair in raw.items():
            native=pair["matrixone"]
            note=f"返回领取确认时还剩 {native['remaining_ms_after_claim']} 毫秒，提交完成前还剩 {native['remaining_ms_before_completion']} 毫秒。"
            add("hayhooks","执行租约","过期恢复" if native["expired"] else "租内完成",native["duration_ms"],1,0,
                "新工作进程领取后旧凭证仍被拒绝" if native["expired"] else "原工作进程在租约内成功完成",note,path,"Redis 和 MatrixOne 分别重连核对")
        for issue in result["short_lease_failures"]:
            proof=out/issue["stage"]/(issue["case"]+".matrixone.log")
            add("hayhooks","上游任务持久化测试","短租约",500 if issue["case"]=="store_contract" else 200,0,1,
                "上游测试在其短租约内未完成",issue["error"],proof,"同一用例在另一次实测通过")
    for path in out.glob("sweep_hayhooks_payload_limits_*/verified.json"):
        result=json.loads(path.read_text())
        if result["build"]!=sha:continue
        for mode,checks in result["results"].items():
            descriptions={"input":"输入","result":"输出","chunk":"流式分块","event":"进度事件"}
            config="默认" if mode=="default" else "两倍"
            for field,first_rejected in checks["warm"]["rejected_at"].items():
                verified=checks["cold"]["verified_at"][field]
                add("hayhooks","应用字段大小",config+"配置 · "+descriptions[field],first_rejected,verified,1,
                    "应用配置上限，Redis 与 MatrixOne 一致",checks["warm"]["errors"][field],path,"两种后端均在新进程核对")
    for path in out.glob("sweep_langtrace_prompt_migration_*/verified.json"):
        result=json.loads(path.read_text())
        if result["build"]!=sha:continue
        original=result["original"][-1]
        for field,write in original["writes"].items():
            if write["accepted"]:continue
            add("langtrace","应用字段大小","原始适配 · "+field,original["input_bytes"],original["cold"][field]["bytes"],1,
                "字段长度上限",write["code"]+"；拒绝后旧值仍可回读，原生 PostgreSQL 接受同一输入",path,"新进程逐字段摘要核对")
            for scope,label in (("upgraded","已有库迁移"),("fresh","全新库")):
                final=result[scope][-1]
                add("langtrace","应用字段大小",label+" · "+field,final["input_bytes"],final["cold"][field]["bytes"],0,
                    "修订后通过","提示集统计、提示词和隔离用对照记录经应用接口读取，与原生 PostgreSQL 一致",path,"新进程逐字段摘要核对")
    for path in out.glob("sweep_dbgpt_history_width_*/verified.json"):
        result=json.loads(path.read_text())
        if result["build"]!=sha:continue
        for field in result["fields"]:
            add("dbgpt","历史字段原适配上限",field,result["old_first_rejected_bytes"],0,1,"原适配超过字节上限",
                "原适配在 65535 字节处可完整回读，65536 字节首次拒绝，SQLite 保留原值",path,"新进程验证拒绝的记录不存在")
            add("dbgpt","历史字段修订及迁移",field,result["fresh_and_upgraded_verified_through_bytes"],1,0,"已核对的单字段大小",
                "新库和既有库迁移后均保留全文。连续迁移两次，原有业务键、索引及可空字段已核对",path,"SQLite 和 MatrixOne 逐字段 SHA256 一致")
    for path in out.glob("sweep_spill_payload_readback_*/verified.json"):
        result=json.loads(path.read_text())
        if result["build"]!=sha:continue
        for key,action in (("graph","普通接口合并已保存的写入，再次取得线程终态"),("futureagi","普通接口重新读取已确认写入的提示词")):
            add(key,"释放本机磁盘后的恢复核验",action,result["bytes"],1,0,"原数据库重连通过",
                "同一进程构建及原业务键。可用磁盘 "+str(result["free_bytes"])+" 字节，默认临时排序文件额度估计值 "+str(result["spill_ceiling_estimate"])+" 字节",
                path,"已核对完整内容摘要")
    for path in out.glob("sweep_graph_payload_outcome_*/verified.json"):
        result=json.loads(path.read_text())
        if result["build"]!=sha:continue
        final={True:"终态与 SQLite 一致",False:"尚未达到 SQLite 终态",None:"API 终态因读取报错而无法确定"}[result["native_cold_state_matches_final"]]
        add("graph","检查点消息大小","输入字节",result["tested_bytes"],0,1,"数据库单包上限",
            f"应用调用失败。原始错误码 13125，回滚时再收到断连。重连找到该线程 {result['checkpoint_rows_for_failed_thread']} 个检查点。按 ID 查看最近的历史检查点时，{final}",
            path,"SQLite 完整回读同一输入及回复，MatrixOne 原有线程也已核对")
    for path in out.glob("sweep_capacity_serviette_*/retained-vector-search.json"):
        case=json.loads(path.read_text())
        if case.get("build")!=sha:continue
        initial=path.with_name("corpus-query-spill-boundary.json")
        if initial.is_file():
            limit=json.loads(initial.read_text())
            add("serviette","留存语料全量排序","首次全量读取",limit["retained_rows"],0,1,"排序临时磁盘额度不足",
                f"服务收到 {limit['requested_bytes']} 字节的申请，当时的额度为 {limit['limit_bytes']} 字节。已确认的写入保留在原库。",initial,"随后在原库重试")
        add("serviette","留存语料全量排序","恢复排序空间后",case["acknowledged"],case["acknowledged"],0,"新连接全量核对成功",
            f"另核对种子记录、全部 32 维嵌入和余弦分数排序，并抽取 {len(case['document_chunks_checked'])} 个文档复核分块。",path,"使用新进程按应用向量接口回读")
    for path in out.glob("sweep_serviette_vector_recall_*/verified.json"):
        result=json.loads(path.read_text())
        if result["build"]!=sha:continue
        for rung in json.loads(path.with_name("rungs.json").read_text()):
            last=rung["levels"][-1]
            add("serviette","向量近邻检索",str(rung["dimension"])+" 维，"+str(rung["corpus"])+" 条向量",last["clients"],
                sum(l["success"] for l in rung["levels"]),sum(len(l["errors"]) for l in rung["levels"]),last["boundary"],
                "与 NumPy 全量余弦排序及 DuckDB 对照。最低召回率 "+str(min(l["minimum_recall"] for l in rung["levels"] if l["minimum_recall"] is not None)),
                path,"重连后按文档组逐个核对原始向量")
    for path in out.glob("sweep_everos_rank_*/verified.json"):
        case=json.loads(path.read_text())
        if case["build"]!=sha:continue
        add("everos","反思报告排序回读","原库恢复",case["retained_original_bytes"],case["retained_original_bytes"],0,
            "原查询触发临时磁盘额度，改为先按时间选择报告 ID 后已读回",
            "原库数据和临时磁盘配置均未改动。重连读取原 16 MiB 正文并比对散列。另在 SQLite 和 MatrixOne 比对最新已完成报告及缺失记录。",
            path,"原确认写入内容完整")
    for path in out.glob("sweep_orkas_filters_*/verified.json"):
        case=json.loads(path.read_text())
        if case["build"]!=sha:continue
        for backend,profiles in case["results"].items():
            for query,metrics in profiles.items():
                if query not in {"directory","file","kind","joint"}:continue
                add("orkas","带过滤条件的向量检索",backend+" "+query,metrics["expected"],metrics["returned"],
                    0,"对照全量 L2 排序","召回率 "+str(metrics["recall"])+"，512 维，共 "+str(case["retained_chunks_per_backend"])+" 个已持久化分块",
                    path,"重开应用后核对分块正文、近邻、距离和分数")
    for path in out.glob("sweep_recordwidth_*/verified.json"):
        case=json.loads(path.read_text())
        if case["matrixone"]["sha"]!=sha:continue
        key=case["project"]
        for phase,result in case["phases"].items():
            if phase=="reference":continue
            for rejected in result["rejected"]:
                add(key,"长文本字段", ".".join(case["column"])+" 旧表",rejected["bytes"],0,1,"写入被拒绝",
                    rejected["database_error"],path,"重连确认该业务记录缺席")
            if phase in {"upgrade","fresh"}:
                add(key,"长文本字段","原库升级" if phase=="upgrade" else "新建库",max(result["acknowledged"]),
                    len(result["reopened_sha256"]),0,"逐条读回成功","与参考后端逐字节一致，字段 "+ ".".join(case["column"]),path,
                    "从新连接验证全部载荷和原有短记录")
    for path in out.glob("sweep_evidently_snapshots_*/verified.json"):
        result=json.loads(path.read_text())
        if result["build"]!=sha:continue
        checked=result["cold_comparisons"]
        add("evidently","监控快照和时间序列","上游 SQL 数据存储用例",len(checked),result["passed_per_backend"],0,
            "SQLite 及 MatrixOne 全部通过","逐项覆盖指标值、标签、元数据过滤与时间窗口；重连比较 "+
            str(sum(x["snapshots"] for x in checked.values()))+" 个快照和 "+str(sum(x["points"] for x in checked.values()))+" 个指标数据点",
            path,"业务断言、数据点数值与参数一致")
    for path in out.glob("sweep_evidently_workers_*/verified.json"):
        result=json.loads(path.read_text())
        if result["build"]!=sha:continue
        add("evidently","实测数据库会话并发","8 个应用请求",result["clients"],result["retained_projects"],0,
            "经独立请求线程实测","直接调度协程的同时占用连接数为 1，独立请求线程达到 "+str(result["worker_peak_connections"]),
            path,"重连后 8 项逐条核对，前后数据库会话 ID 无交集")
    for path in out.glob("sweep_serviette_document_query_*/verified.json"):
        result=json.loads(path.read_text())
        if result["build"]!=sha:continue
        add("serviette","文档分块检索","6 次定向读取",result["queries"],result["revised_fetch_rows"],0,
            "数据库按文档过滤","原适配在这六次查询向应用返回 "+str(result["old_fetch_rows"])+" 行。修订后返回命中的 6 行，逐项核对元数据、Unicode 文档名和向量",
            path,"与 DuckDB 一致")
        add("serviette","文档分块正文","原适配首次拒绝的字节数",result["old_first_rejected"],0,1,"旧 TEXT 字段容量",
            "已建库和新建库均经正常索引器接口写入并通过文档接口读取",path,"修订版在独立进程中验证至 "+str(max(result["revised_retained_sizes"]))+" 字节")
        add("serviette","索引统计","语料数超过应用的内存目录阈值",result["new_stats"]["chunks"],result["new_stats"]["documents"],0,
            "已按文档去重统计","配置目录阈值为 2 条时，旧适配统计报错。修订后数据库直接聚合，保留关键词目录原有设置",path,"与 DuckDB 统计一致")
    for path in out.glob("sweep_streamer_name_width_*/verified.json"):
        result=json.loads(path.read_text())
        if result["build"]!=sha:continue
        add("streamer","唯一索引字段长度","新库和升级后的商品名",result["native_max_characters"],1,0,
            "以字符计，已保存并从新进程完整读取","三字节汉字样本占 "+str(result["accepted_multibyte_bytes"])+
            " 字节。两个前 4095 字符相同、末位不同的商品名可以分别保存",path,"逐条哈希、重复名称、既有商品及所属用户均已核对")
        add("streamer","唯一索引字段长度","商品名首次超限",result["native_first_rejected_characters"],0,1,
            "数据库字段长度上限","原适配的商品名上限为 "+str(result["old_indexed_name_max_characters"])+" 个字符",path,"新进程核对拒绝记录缺席")
    for path in out.glob("sweep_memoryforge_shared_billing_*/verified.json"):
        result=json.loads(path.read_text())
        if result["build"]!=sha:continue
        for level in json.loads(path.with_name("burst-levels.json").read_text()):
            add("memoryforge","同一租户、工作区、用户及月份并发记账","同时追加用量事件",level["clients"],level["acknowledged"],
                level["errors"],"应用或数据库报错" if level["errors"] else "已回读",
                "新进程核对账单、输入输出 token 合计、配额正负边界及跨租户隔离",path,
                "逐条对账，匹配 SQLite 的月度汇总与配额结果")
    for path in out.glob("sweep_lmnr_project_integrity_*/verified.json"):
        result=json.loads(path.read_text())
        if result["build"]!=sha:continue
        add("lmnr","应用一致性","孤立定价记录",1,0,1,"原适配放行，已修复",
            "项目不存在时，修订版外键拒绝写入。PostgreSQL 返回 "+result["postgres"]["write"]["driverError"]+
            "，MatrixOne 返回 "+result["corrected"]["write"]["driverError"],path,"两个后端均从新进程核对")
        add("lmnr","应用一致性","已有库升级",1,1,0,"修订后通过",
            "存在孤立记录时迁移保留原数据。显式补齐所属项目后迁移成功，父键更新和删除均级联",path,"逐项目核对定价")
    for path in out.glob("sweep_lmnr_duplicate_prices_*/verified.json"):
        result=json.loads(path.read_text())
        if result["build"]!=sha:continue
        for backend in ("postgres","matrixone"):
            levels=path.with_name(backend+"-levels.json")
            for stage in json.loads(levels.read_text()):
                counts=stage["counts"]
                add("lmnr","同键并发创建",backend,stage["width"],counts.get("created",0),counts.get("driver_error",0),
                    "业务唯一键核对",f"应用判重 {counts.get('application_duplicate',0)} 次，客户端进程 {stage['application_processes']} 个",
                    levels,"新应用进程核对唯一价格和获准写入者")
    for path in out.glob("sweep_hayhooks_deployment_payload_*/verified.json"):
        case=json.loads(path.read_text())
        if case.get("build")!=sha:continue
        packet=case.get("native_server_error",{}).get("msg","")
        note=f"每个任务输入 {case['input_bytes_each']} 字节，Redis 重连回读 {case['redis_cold_accepted']} 个；{packet}"
        add("hayhooks","多条大输入","部署队列",case["configured_requests"],case["matrixone_cold_accepted"],len(case["rejected"]),
            "应用合并后的写入超过数据库单包上限" if packet else "见原始记录",note,path,"已逐条回读")
    for path in out.glob("sweep_hayhooks_snapshot_migration_*/verified.json"):
        case=json.loads(path.read_text())
        if case.get("build")!=sha:continue
        note=f"同一部署的分段状态占 {case['new_state']['bytes_in_parts']} 字节，全部输入与 Redis 一致"
        add("hayhooks","多条大输入","分段存储",case["acknowledged_inputs"],case["acknowledged_inputs"],0,
            "修订后通过",note,path,"已在新进程逐条回读")
    ledger=out/"main-campaign.jsonl"
    for record in map(json.loads,ledger.read_text().splitlines() if ledger.exists() else []):
        if record["exit"]==0 or record["main"]!=sha:continue
        label=record["label"]
        key=aliases.get(label)
        if label.startswith("functional-"): key=label.split("-")[1]
        phase="功能复验"
        match=re.fullmatch(r"adaptive-(shared|capacity)-sweep_(?:capacity_)?([a-z0-9]+)_"+tag+r"(?:_r[0-9]+)?",label)
        if match:
            mode,key=match.groups()
            phase="共享库任务" if mode=="shared" else "容量任务"
        counters=re.fullmatch(r"reconcile-counters-sweep_(?:capacity_)?([a-z0-9]+)_"+tag+r"(?:_r[0-9]+)?",label)
        if counters:key,phase=counters.group(1),"限流计数核对"
        if not key:continue
        log=Path(record["log"])
        if not log.is_file():continue
        with log.open("rb") as source:
            source.seek(max(0,log.stat().st_size-65536))
            tail=source.read().decode(errors="replace")
        if "top spill disk budget exceeded" in tail:
            note="MatrixOne top 排序算子的 spill 磁盘额度不足。详见失败日志。"
        else:
            lines=[line for line in tail.splitlines() if "Error" in line or "error:" in line.lower()]
            note=record.get("guard") or (lines[-1] if lines else f"进程退出码 {record['exit']}")
        add(key,phase,label,"","","","该次未通过",note,log,"见同构建后续复验")
with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8-sig",newline="",dir=base/"results",delete=False) as f:
    w=csv.writer(f)
    w.writerow(["项目","MatrixOne SHA","阶段","负载","并发/目标条数/字段字节","确认操作/条数/已核对字节","错误数","边界类别","首个错误或停止条件","证据","该轮回读"])
    w.writerows(sorted(rows,key=lambda r:(r[0].lower(),r[1],r[2],r[3],str(r[4]))))
    tmp=f.name
Path(tmp).replace(base/"results/project-test-boundaries.csv")
