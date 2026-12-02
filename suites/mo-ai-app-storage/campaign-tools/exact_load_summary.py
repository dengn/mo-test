"""One readable row per delivered application revision with a complete same-build pair."""
import csv
import json
from pathlib import Path
from tempfile import NamedTemporaryFile


def write_summary(base, pairs, adaptations, classify_capacity):
    def load(relative):
        return json.loads((base / relative).read_text())

    builds = {}
    for sha in {pair["build"] for pair in pairs}:
        stage = Path("batch-" + sha[:8]) / "results"
        live = load(stage / "main-live-verified.json")
        assert live["sha"] == sha
        builds[sha] = (load(stage / "main-version.json")["checked_at"], live["binary_sha256"])

    newest = {}
    for pair in pairs:
        repo = pair["project"].lower()
        app = adaptations[repo]
        if (app["app_commit"], app["sha256"]) != (pair["app_commit"], pair["adapter_sha256"]):
            continue
        if repo not in newest or builds[pair["build"]][0] > builds[newest[repo]["build"]][0]:
            newest[repo] = pair

    columns = ["GitHub 项目", "实测业务路径", "上游源码", "适配方式", "适配文件", "适配文件 SHA256", "MatrixOne main 提交", "运行二进制 SHA256"]
    profiles = (("read","读"), ("write","写"), ("mixed","混合"))
    for _, label in profiles:
        columns.extend(label+title for title in ("最高无错在途请求数", "无错峰值操作/秒", "峰值档在途请求数", "峰值档 P95 毫秒", "停止档在途请求数", "停止条件"))
    columns.extend(["共享阶段成功操作数", "共享阶段错误数", "共享阶段重连核对的写入数", "独立容量重连核对的业务键数",
                    "容量配置写并发", "容量阶段写错误数", "容量值性质", "容量原始停止条件", "功能证据", "并发逐档记录", "容量逐档记录", "容量回读证据"])
    out = base / "results"
    with NamedTemporaryFile(mode="w", encoding="utf-8-sig", newline="", dir=out, delete=False) as tmp:
        writer = csv.writer(tmp)
        writer.writerow(columns)
        for repo, pair in sorted(newest.items()):
            app = adaptations[repo]
            sha = pair["build"]
            shared_path = Path(pair["shared"]["evidence"])
            capacity_path = Path(pair["capacity"]["evidence"])
            phases_path = shared_path.with_name("phases.json")
            phases = load(phases_path)
            shared, capacity = load(shared_path), load(capacity_path)
            write_errors = capacity.get("write_errors")
            if write_errors is None:
                counts = {"ack": 0, "error": 0}
                with (base / capacity_path.with_name("writes.jsonl")).open() as journal:
                    for entry in journal:
                        counts[json.loads(entry)[0]] += 1
                assert counts["ack"] == capacity["verified_write_acks"]
                write_errors = counts["error"]
            row = [pair["project"], app["workload_scope"], app["upstream"], app["integration"], app["artifact"], app["sha256"], sha, builds[sha][1]]
            for profile, _ in profiles:
                measured = [s for s in phases if s["profile"] == profile]
                successes = [s for s in measured if s["ack"] > 0 and not s["errors"]]
                peak = max(successes, key=lambda s:s["ops_s"]) if successes else {}
                stop = next(s for s in reversed(measured) if s["boundary"])
                row.extend([max((s["clients"] for s in successes), default=None),
                            round(peak["ops_s"], 3) if peak else None, peak.get("clients"), peak.get("p95_ms"), stop["clients"], stop["boundary"]])
            row.extend([shared["total_acks"], shared["errors"], shared["verified_write_acks"], capacity["verified_write_acks"],
                        capacity.get("max_configured_writers", capacity.get("workers")), write_errors,
                        classify_capacity(capacity["boundary"]), capacity["boundary"], pair["functional"]["evidence"],
                        str(phases_path), str(capacity_path.with_name("levels.json")), str(capacity_path)])
            assert len(row) == len(columns)
            writer.writerow(row)
        temp = Path(tmp.name)
    temp.replace(out / "verified-source-load-results.csv")
