"""Attribute errors on the 100 selected project runs using their journals and application logs."""
import csv
import json
import re
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile


def write_attribution(base, selected):
    columns = ["GitHub 项目", "MatrixOne main 提交", "归属", "错误次数", "判定依据", "原始业务日志", "辅助证据"]
    accounted = 0
    with NamedTemporaryFile("w", dir=base/"results", newline="", encoding="utf-8-sig", delete=False) as output:
        writer = csv.writer(output)
        writer.writerow(columns)
        for row in selected:
            expected = int(row["共享阶段错误数"])
            if not expected:
                continue
            repo = row["GitHub 项目"]
            folder = Path(row["并发逐档记录"]).parent
            journal = folder/"events.jsonl"
            methods, errors = {}, []
            with (base/journal).open() as stream:
                for entry in stream:
                    event, key, *value = json.loads(entry)
                    if event == "intent":
                        methods[key] = value[0]
                    elif event == "error":
                        errors.append((methods.pop(key), key, value[0]))
                    elif event == "ack":
                        methods.pop(key)
            assert len(errors) == expected and not methods
            log = folder.parent/("adaptive-shared-" + folder.name + ".log")
            recovered_pool_errors = False
            if repo.lower() == "langroid/langroid" and (base/log).exists():
                queries = re.findall(r"Failed to execute query: ([^\n]+)\n([^\n]*)", (base/log).read_text())
                pending = [(method, key) for method,key,msg in errors if msg == "AssertionError()"]
                recorded_inserts = {int(m[1]) for sql,_ in queries
                                    if (m := re.fullmatch(r"INSERT INTO evaluations \(id,score\) VALUES \((\d+),\d+\)", sql))}
                stored_reads = sum(sql == "SELECT score FROM evaluations WHERE id=-1" for sql,_ in queries)
                recovered_pool_errors = bool(queries) and all("QueuePool limit" in msg for _,msg in queries) and (
                    len(queries) == len(pending) and stored_reads == sum(m == "read" for m,_ in pending)
                    and recorded_inserts == {key for m,key in pending if m == "write"})
            by_reason = Counter()
            for _,_,msg in errors:
                proof = ""
                if "QueuePool limit" in msg:
                    category, detail = "客户端连接池", "SQLAlchemy 报连接池已满，等待连接超时。"
                elif recovered_pool_errors and msg == "AssertionError()":
                    category, detail = "客户端连接池", f"应用日志中失败的 INSERT 业务键、SELECT 次数及 {len(queries)} 条错误与请求日志逐类一致，底层错误均为 QueuePool 超时。"
                    proof = str(log)
                elif "nonterminal execution limit reached" in msg:
                    category, detail = "应用准入", "Hayhooks 达到未终结任务数上限。"
                elif "could not acquire the sequence row within 8 attempts" in msg and "20101" in msg:
                    category, detail = "MatrixOne 序列分配", "nextval 分配业务 ID 时争用序列行，服务端耗尽八次重试并返回 20101。"
                elif msg == "TimeoutError()":
                    category, detail = "超时，根因未确定", "请求在测试中超时。请求日志没有给出足以区分应用、驱动或数据库的内部原因。"
                else:
                    category, detail = "待归因", msg
                by_reason[category,detail,proof] += 1
            for (category,detail,proof),count in sorted(by_reason.items()):
                writer.writerow([repo,row["MatrixOne main 提交"],category,count,detail,str(journal),proof])
                accounted += count
        assert accounted == sum(int(r["共享阶段错误数"]) for r in selected)
        temp = Path(output.name)
    temp.replace(base/"results/selected-workload-error-attribution.csv")


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    with (root/"results/verified-source-load-results.csv").open(encoding="utf-8-sig") as stream:
        write_attribution(root,list(csv.DictReader(stream)))
