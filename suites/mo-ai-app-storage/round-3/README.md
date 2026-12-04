# 第三轮 · 50 个 AI 项目的 MatrixOne 业务存储测试

本轮固定 MatrixOne 官方 main 提交 `66002aa3fd0759485f1e2d3cf25c239d46ca2214`，从源码构建后通过 50 个应用的存储接口运行。与前两轮的 150 个 GitHub 仓库 ID 交集为零。项目表列出了每个上游提交、被测业务路径、读写吞吐和证据目录。[50 个项目](results/projects.csv) · [中文报告](results/report-zh.md) · [引擎构建核对](results/engine-recheck.json)

| 实测项目 | 结果 |
|---|---|
| 读、写、混合和容量负载 | 最终运行共 1,314 档，逐档记录并发数、成功数、错误、吞吐、P95 延迟和停止原因。[档位 CSV](results/load-levels.csv) |
| 独立进程读回 | 并发阶段 209,839 个业务对象，容量阶段 303,104 个，全部逐项核对。[项目结果](results/audited.json) |
| 大小输入混合 | 50 个项目均完成 1、16、128 KiB 输入的混合测试，每个项目的 29 个写后读结果分别与 SQLite 和新进程读回结果核对。[混合负载记录](results/size-audit.json) |
| 实测边界 | 测试机 CPU 配额 4 核、内存 16 GiB。2 个项目到达 128 客户端，29 个项目到达每项目 8,192 个对象的容量预算。[环境和停止条件](results/runtime-inventory.json) |

## 源码与问题复核

每个项目的最终运行目录包含 `source/upstream`、`source/adapted`、`matrixone.patch` 和调用业务接口的 `driver.py`。项目级 `verified.json` 指明最终运行。公共负载驱动和每个上游的许可证可以直接浏览。[项目代码](projects) · [公共驱动](bench) · [许可证](licenses)

- ChiKen 在消息序列化至 65,536 字节时遇到列宽错误并向调用方正常返回。留有独立 SQL 核对、宽列迁移和传播写入异常的补丁验证。[边界探测](results/chiken-boundary/report.json) · [补丁验证](results/chiken-boundary/fix.json) · [四个项目的迁移 SQL 索引](results/width-migrations.csv)
- Couvbat/Jarvis 在新连接重复建表时遇到锁冲突。首轮错误与调整初始化后的并发、容量结果均已保留。[前后对照](results/jarvis-schema-comparison.json)
- Lasagna 初版适配在新进程中因本地 SQLite 文件缺失而直接返回缓存未命中。独立连接核实原库已有全部 2,112 条正确记录。[原始读回检查](results/lasagna-cold.json)

## 离线核验

在本目录使用 Python 3.12 或更高版本运行下列命令。验证仅需标准库，覆盖归档与公开源码的 SHA-256、前两轮的仓库排除清单，以及从原始回执重新计算的三项审计。完整归档还包含每次运行实际使用的驱动、首次失败日志、重连记录和构建证据。[原始归档](mo-ai-200-round3-evidence.tar.gz) · [归档 SHA-256](mo-ai-200-round3-evidence.sha256)

```bash
python3 verify.py
```

## 复跑单个项目

在原测试机上，以 AG3NT 的嵌入缓存为例。先解包到一个新的目录，再连接原测试环境的 Python 依赖及同一实例的全局负载锁。复跑使用独立数据库，输出保存在解包目录的 `replays/ag3nt/`。

```bash
python3 verify.py --extract /tmp/mo-ai-round3
cd /tmp/mo-ai-round3
ln -s /workspace/mo-ai-200/deps deps
ln -s /workspace/mo-ai-200/envs envs
ln -s /workspace/mo-ai-200/results/.load.lock results/.load.lock
/workspace/mo-ai-dec/current-batch/toolkit-venv/bin/python bench/replay_snapshot.py ag3nt
```

在其他测试机上复跑需要准备项目依赖与专用本机 MatrixOne 实例。原驱动连接 `127.0.0.1:16061`，核对运行实例的 Git 提交和构建时间，并创建隔离数据库。自行编译时应记录本次构建身份，原始构建和负载结果保存在归档中。[依赖版本](results/runtime-inventory.json) · [原构建身份](results/live-build.json)
