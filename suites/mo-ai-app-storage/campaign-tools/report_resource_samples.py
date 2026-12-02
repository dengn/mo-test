"""Export OS measurements for completed MatrixOne application workloads with their original time window."""
import csv
from datetime import datetime
import json
from pathlib import Path
import sys
import tempfile

base=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(base/"current-batch/bench"))
from adaptive_queue import FOUNDATION
from project_catalog import names

columns=["GitHub 项目","MatrixOne SHA","任务","负载","在途请求数或写入目标条数","当档应用进程数","应用并发模型","采样时长秒",
         "已确认操作或累计写入数","错误数","MatrixOne 进程 CPU 秒","MatrixOne 平均占用 CPU 核数",
         "两端采样最高 MatrixOne RSS 字节","整个测试环境 CPU 秒","整个测试环境受限流周期数",
         "整个测试环境 OOM 终止次数","分设备整个测试环境读写字节增量（JSON）","期末剩余磁盘字节","证据"]
with tempfile.NamedTemporaryFile(dir=base/"results",mode="w",encoding="utf-8-sig",newline="",delete=False) as dest:
    table=csv.writer(dest)
    table.writerow(columns)
    for build in sorted(base.glob("batch-*/results/main-version.json")):
        meta=json.loads(build.read_text())
        sha=meta["commit"]
        if build.parent.parent.name!="batch-"+sha[:8]:continue
        for receipt in sorted(build.parent.glob("sweep_*/readback.json")):
            proof=json.loads(receipt.read_text())
            if proof.get("build")!=sha or proof.get("binary_sha256")!=meta["binary_sha256"] or not proof.get("verified_write_acks"):continue
            project=proof["project"]
            repo=names[FOUNDATION.get(project,project)]
            for file in ("phases.json","sustained.json","random-reads.json","levels.json"):
                path=receipt.with_name(file)
                if not path.is_file():continue
                for stage in json.loads(path.read_text()):
                    start,end=stage.get("environment_before",{}), stage.get("environment_after",{})
                    if not start.get("at") or not end.get("at"):continue
                    seconds=(datetime.fromisoformat(end["at"])-datetime.fromisoformat(start["at"])).total_seconds()
                    if seconds<=0:continue
                    c0,c1=start["cpu"],end["cpu"]
                    cpu=round((int(c1["usage_usec"])-int(c0["usage_usec"]))/1e6,4)
                    s0,s1=start.get("server"),end.get("server")
                    server_cpu=server_cores=max_rss=""
                    if s0 and s1 and (s0["pid"],s0["start_ticks"])==(s1["pid"],s1["start_ticks"]):
                        ticks=sum(s1[k]-s0[k] for k in ("user_ticks","system_ticks"))
                        server_cpu=ticks/s0["ticks_per_second"]
                        server_cores=round(server_cpu/seconds,3)
                        max_rss=max(s0["rss_bytes"],s1["rss_bytes"])
                    devices={}
                    early,late=start.get("cgroup_io_by_device",{}),end.get("cgroup_io_by_device",{})
                    for device in early.keys() & late.keys():
                        devices[device]={k:late[device][k]-early[device][k] for k in ("rbytes","wbytes")}
                    oom=""
                    if "cgroup_memory_events" in start and "cgroup_memory_events" in end:
                        oom=end["cgroup_memory_events"]["oom_kill"]-start["cgroup_memory_events"]["oom_kill"]
                    table.writerow([repo,sha,receipt.parent.name,stage.get("profile","容量写入"),stage.get("clients",stage.get("target")),
                        stage.get("application_processes"),stage.get("application_client_model"),round(seconds,4),stage.get("ack",stage.get("acknowledged")),stage.get("errors"),server_cpu,server_cores,max_rss,cpu,
                        int(c1["nr_throttled"])-int(c0["nr_throttled"]),oom,json.dumps(devices,sort_keys=True) if devices else "",
                        end.get("disk_free_bytes"),str(path.relative_to(base))])
    tmp=Path(dest.name)
tmp.replace(base/"results/project-resource-measurements.csv")
