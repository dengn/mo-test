"""Index evidence for the engine behaviours isolated from application and pool failures."""
import csv
import json
from pathlib import Path
from tempfile import NamedTemporaryFile


def write_engine_findings(base):
    rows=[]
    receipt=base/"results/github-issue-receipts.json"
    public=json.loads(receipt.read_text()) if receipt.is_file() else {}
    top_issue=public.get("top_issue",{}).get("url","")
    seq_issue=public.get("sequence_issue",{}).get("url","")
    for path in sorted(base.glob("batch-*/results/sweep_mlflow*/*json")):
        if path.name=="direct-sql-plans.json":
            result=json.loads(path.read_text())
            trials=[(r["sql_limit"],r["result"].get("error_code",0)) for r in result["observations"]]
            size=result["available_bytes"]
        elif path.name=="verified.json" and path.parent.name.startswith("sweep_mlflow_top_boundary_"):
            result=json.loads(path.read_text())
            trials=[(r["sql_limit"],r.get("code",0)) for r in result["direct_sql"]]
            size=result["disk_free_bytes"]
        else:
            continue
        observed="，".join(f"LIMIT {n} {'返回五行' if code==0 else '报错 '+str(code)}" for n,code in trials)
        rows.append(["MLflow 指标历史的 Top 排序","直接 SQL 复验",result["build"],
                     f"同一连接及同一五行业务数据，文件系统可用 {size} 字节。",observed,
                     str(path.relative_to(base)),top_issue,"相关工单 https://github.com/matrixorigin/matrixone/issues/32227 描述 GROUP BY 的默认磁盘额度。"])
    for path in sorted(base.glob("batch-*/results/sweep_mlflow_top_boundary_*/standalone-five-rows.json")):
        result=json.loads(path.read_text())
        observed="，".join(f"LIMIT {r['limit']} "+(f"返回 {len(r['result'])} 行" if isinstance(r["result"],list)
                          else f"报错 {r['result']['code']}") for r in result["cases"])
        rows.append(["Top 排序的五行用例","独立建表、五行数据及纯 SQL 复验",result["build"],
                     "完整建表、插入和排序 SQL 已一并留存。",observed,str(path.relative_to(base)),top_issue,"公开工单包含可直接执行的复现用例。"])
    with (base/"results/selected-workload-error-attribution.csv").open(encoding="utf-8-sig") as source:
        for r in csv.DictReader(source):
            if r["归属"]=="MatrixOne 序列分配":
                rows.append(["PySpur 输出文件 ID 分配","选定项目共享负载",r["MatrixOne main 提交"],
                             "真实应用模型在同一数据库并发创建文件记录。",f"{r['错误次数']} 次收到服务端序列行争用错误 20101。",
                             r["原始业务日志"],seq_issue,"序列分配器在八次重试后返回该错误。"])
    for path in sorted(base.glob("batch-*/results/sweep_pyspur_sequence_*/verified.json")):
        result=json.loads(path.read_text())
        rows.append(["PySpur 输出文件 ID 分配","独立应用复验",result["build"],
                     "依次以 1、8、16、32、1 个写客户端创建输出文件，随后重新连接并逐个读取。",
                     f"{result['requested']} 次请求，{result['verified_acknowledged']} 次成功并核对，"
                     f"{result['sequence_allocation_errors']} 次服务端序列分配错误，其他错误 {result['other_errors']} 次。",
                     str(path.relative_to(base)),seq_issue,"本轮失败请求的业务键也经独立数据库连接核对。"])
    for path in sorted(base.glob("batch-*/results/sweep_pyspur_native_sequence_*/verified.json")):
        result=json.loads(path.read_text())
        rows.append(["并发分配序列 ID","独立 PyMySQL 事务复验",result["build"],
                     "每个客户端在同一事务中先 SELECT nextval，再插入行。每个写并发档使用独立的客户端连接。",
                     f"{result['calls']} 次请求，{result['ack']} 次成功，{result['sequence_errors']} 次序列分配错误，其他错误 {result['other_errors']} 次。",
                     str(path.relative_to(base)),seq_issue,"通过重连核对已确认的 ID 和业务键。"])
    with NamedTemporaryFile("w",dir=base/"results",encoding="utf-8-sig",newline="",delete=False) as dest:
        writer=csv.writer(dest)
        writer.writerow(["主题","验证方式","MatrixOne main 提交","条件","结果","证据","上游工单","说明"])
        writer.writerows(rows)
        temporary=Path(dest.name)
    temporary.replace(base/"results/matrixone-engine-findings.csv")

if __name__=="__main__":
    write_engine_findings(Path(__file__).resolve().parents[1])
