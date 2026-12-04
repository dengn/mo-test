# 100 个 AI 项目的 MatrixOne 存储测试

本页收录第一轮 100 个项目。第二轮和第三轮各新增 50 个，按 GitHub 仓库 ID 去重，三轮累计 200 个独立项目。[第二轮代码、用例与报告](round-2/README.md) · [第三轮代码、用例与报告](round-3/README.md)

每个项目都有固定的上游提交、实际调用的业务接口、功能对照、并发读写和独立容量用例。用项目索引可以找到对应的源码、脚本、MatrixOne 提交和重连读回记录。[项目索引](PROJECTS.md) · [逐项目实测指标](results/verified-source-load-results.csv)

| 目录 | 内容 |
|---|---|
| `projects/<owner>/<repo>/` | `case.json` 记录上游版本、业务路径和测试入口。`source/` 保留应用改动及配套锁文件应用后的完整文件，路径与上游一致。`licenses/` 保留该版本的许可文本。 |
| `patches/` | 83 个项目的补丁。`dependency-locks/` 下另有 12 份配套锁文件补丁。先应用项目补丁，再按项目清单顺序应用锁文件补丁。 |
| `bench/` | 功能对照、并发读写、容量、重连和专项边界测试的源码。包括 Python、TypeScript、JavaScript、Go、PHP、Rust 和 shell 驱动。 |
| `matrixone-sqlalchemy/`、`matrixone-langchain/` | 测试使用的共享方言和存储适配器。LangGraph 的独立持久化实现见 [matrixone_graph.py](bench/matrixone_graph.py)。16 个项目使用上游存储接口及连接配置。 |
| `history/` | 11 次 MatrixOne 构建的测试源码清单。按项目选定的最终负载来自其中 9 次构建。 |
| `results/` | 适配、补丁检验、运行时依赖、SQL 建表输入、指标与引擎问题记录。 |
| `campaign-tools/` | 原测试活动使用的结果核对及批次管理源码。 |

## 查找和还原一个项目

在本目录运行。Python 3.11 或更高版本的标准库即可校验和还原材料。以下示例把 Streamer Sales 的测试驱动和应用源码放入一个新目录。

```bash
python3 suite.py verify
python3 suite.py show PeterH0323/Streamer-Sales

BATCH=$(python3 suite.py harness PeterH0323/Streamer-Sales shared /tmp/mo-streamer-replay)
python3 suite.py checkout PeterH0323/Streamer-Sales "$BATCH/sources/streamer"
```

`harness` 的第二个参数可选 `functional`、`shared` 或 `capacity`。它还原该阶段使用的驱动、依赖清单和共享方言。200 组负载中，173 组有运行时完整源码清单，13 组记录了核心驱动，另 14 组仅能追溯到批次快照。每个阶段的 `source_basis` 给出相应依据。功能用例取该批次归档的源码。

`checkout` 需要 Git 和 GitHub 读权限。它检出记录的提交，应用补丁与锁文件，并逐文件和 `source/` 核对。Mindshub 的补丁应用到父仓库固定的 `backend/core_agent` 子模块。上游完整代码可通过此命令还原。各项目及组件的许可说明见[版本和许可清单](results/tested-source-licenses.json)。

## 在本机执行测试

使用专用 Linux 测试实例。历史驱动连接 `127.0.0.1:16001`，使用 MatrixOne 本地测试账号并创建独立数据库。并发和容量测量依赖 Linux 的 `/proc` 与配置了数值内存上限的 cgroup v2。构建与采样期间使用独立实例，避免其他负载干扰数据。

1. 将 `case.json` 中的 `matrixone_commit` 检出到 `$BATCH/sources/matrixone-main`，按该版本的 MatrixOne 构建说明生成 `mo-service`。准备好其原生动态库。在独立终端用 `python3 "$BATCH/bench/launch_main.py"` 启动。这个入口保存本次服务的 PID、字节摘要和编译版本。
2. 按 `$BATCH/results/package-versions/environments.json` 中选定环境的版本清单配置项目解释器。版本文件首行是原解释器信息。应用包使用上一步还原的上游源码及适配。Python 方言可在需要的环境运行 `python -m pip install -e "$BATCH/../matrixone-sqlalchemy"`。Node、Go、Rust、PHP 用例还需要相应工具链和驱动依赖，参考功能模块、构建脚本和项目锁文件。部分参考后端需要其本地数据库服务。
3. 用已安装 PyMySQL 的解释器执行 `bench/main_ready.py`，将本次核验输出保存到 `results/main-live-verified.json`。再用项目解释器执行 `case.json` 中的入口与参数。每次使用新的测试库名。部分历史专项脚本使用原工作目录的绝对路径，换机器时需在还原副本中调整。

以 Streamer Sales 为例，下面的命令假设所需环境已分别放在 `venv/` 和 `streamer-venv/`，且服务已就绪。

```bash
cd "$BATCH"
venv/bin/python bench/main_ready.py > results/readiness.tmp && mv results/readiness.tmp results/main-live-verified.json
export PYTHONPATH="$BATCH/sources/streamer:$BATCH/../matrixone-sqlalchemy"
run_id=$(date +%s)
streamer-venv/bin/python bench/component_trial.py streamer "case_streamer_$run_id"
streamer-venv/bin/python bench/adapter_smoke.py streamer
streamer-venv/bin/python bench/app_sweep.py streamer "sweep_streamer_$run_id"
streamer-venv/bin/python bench/capacity_sweep.py streamer "sweep_capacity_streamer_$run_id"
```

该例的功能用例核对商品创建、售价更新、分页、跨用户隔离和软删除。共享测试分别加压读、写和混合操作，容量测试逐档增加业务键，随后重连核对已确认的写入。指标表注明每个项目的负载、错误数和停止条件。引擎侧的两个现象可从上游工单跟踪。[排序分页 #33681](https://github.com/matrixorigin/matrixone/issues/33681) · [序列分配 #32114](https://github.com/matrixorigin/matrixone/issues/32114)
