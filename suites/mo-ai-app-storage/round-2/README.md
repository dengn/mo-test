# 第二轮 · 50 个 AI 项目的 MatrixOne 存储测试

本轮通过 50 个应用的业务存储接口写入、读取并校验合成数据。按 GitHub 仓库数字 ID 与第一轮的 100 个项目去重，两轮累计 150 个项目。每个项目的上游版本、业务范围、吞吐和停止条件均可独立查看。[逐项目报告](results/report-zh.md) · [项目清单](results/projects.csv) · [1,318 个负载档位](results/load-levels.csv)

采用本轮开始时的 MatrixOne 官方 main 提交 `6302cd4e33f0fb61eb99ea1ddc6e698ccdc6825d`。在 4 核 CPU 配额、16 GiB 内存限额的测试机上，6 个项目运行到 128 并发，15 个项目达到每个项目 8,192 个业务对象的容量测试上限。独立进程按写入回执逐条校验了并发阶段的 85,319 个对象和容量阶段的 234,496 个对象。[运行版本核对](results/engine-recheck.json) · [环境及负载配置](results/runtime-inventory.json)

## 查阅代码与结果

| 路径 | 内容 |
|---|---|
| [projects](projects) | 每个项目的最终运行目录中，`source/upstream` 和 `source/adapted` 按上游路径保存用例实际调用的源码，`case.json` 固定上游提交。48 个项目提供非空 `matrixone.patch`。项目专用驱动保存在 `source/driver.py`，共用入口见 [application.py](bench/application.py)。 |
| [licenses](licenses) | 各个项目固定版本的许可文本，以项目目录名对应。 |
| [bench](bench) | 应用调用、SQLite 接口适配、功能对照、读写混合负载、容量、独立重连和宽字段复测入口。各次运行实际使用的驱动快照随归档保存。 |
| [逐项目迁移 SQL](results/width-migrations.csv) | 45 个项目扩列后的实测结果。根据表中 evidence 路径可查看对应的 `migration.sql`。 |
| [原始归档](mo-ai-50-evidence.tar.gz) | 原始构建配置、逐次运行的驱动和补丁、写入回执、错误日志、重连记录和对照实验。包含首次失败及修正后的运行。 |

## 离线核验

在本目录使用 Python 3.12 或更高版本运行。脚本核对归档和文件 SHA-256、源码与 Git blob、第一轮排除集、各档结果、写入回执和独立重连数量。

```bash
python3 verify.py
```

用 `--extract` 可将所有材料保留在一个新目录，例见下节。报告中的证据路径以解包目录为起点。[归档校验值](mo-ai-50-evidence.sha256)

## 复跑一个应用

下面以 AiMemo 的笔记分块和向量最近邻查询为例。在原测试机上，先解包，再使用已固定的数据库实例与依赖，和同一实例的其余负载共用锁。每次重跑创建新数据库，结果写入解包目录下的 `replays/aimemo/`。

```bash
python3 verify.py --extract /tmp/mo-ai-round2
cd /tmp/mo-ai-round2
ln -s /workspace/mo-ai-150/deps deps
ln -s /workspace/mo-ai-150/envs envs
ln -s /workspace/mo-ai-150/results/.load.lock results/.load.lock
/workspace/mo-ai-dec/current-batch/toolkit-venv/bin/python bench/replay_snapshot.py aimemo
```

在另一台 Linux 测试机上，按环境清单为项目准备 Python 依赖。原驱动连接专用本机实例 `127.0.0.1:16051`，并校验 Git 提交和构建时间戳。自行从同一提交重建时，需要在解包副本的 `results/live-build.json` 中记录新二进制实测的摘要和 SQL 构建身份。使用 PostgreSQL 参考后端或独立 LangChain 版本的用例，还需准备各自的解释器和依赖。[环境版本](results/runtime-inventory.json) · [原始构建身份](results/live-build.json)
