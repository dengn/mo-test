# MatrixOne 新增 50 个 AI 项目的业务存储测试

截至 2026-12-02T18:37:32.010103+00:00，已核验 **50/50** 个新增项目。上一轮 100 个仓库与本批 50 个仓库的 GitHub 数字 ID 交集为零。

本批使用官方 main 提交 `6302cd4e33f0fb61eb99ea1ddc6e698ccdc6825d` 的源码构建。运行二进制的 SHA-256 为 `5a376838e4b0b7e52923eda697df177ccc6c8cf70bf2cc903152a0cf62572776`。SQL 返回的 Git 提交前缀、构建时间戳和运行进程已核对。

独立进程逐项读回了并发测试中确认写入的 85,319 个业务对象，以及独立容量测试中的 234,496 个业务对象。同一个项目的重复运行只计一次。并发或容量阶梯触及错误的项目有 8 个。

共记录 1,318 个负载档位。6 个项目实际运行到 128 并发，15 个项目在容量档写入并逐项读回 8,192 个业务对象。其余项目的停止原因和每档耗时见[档位 CSV](load-levels.csv)。

## 实测边界

在横向可比的功能用例中，45 个项目出现参考后端接受、MatrixOne 初版适配拒绝的输入大小。详细记录保留输入字节、成功输出摘要和首个错误。

- `TEXT` 在对照中成功重连读回的最大样本为 65,535 字节。首个失败样本为 65,536 字节。
- `MEDIUMTEXT` 在对照中成功重连读回的最大样本为 1,048,576 字节。
- `LONGTEXT` 在对照中成功重连读回的最大样本为 1,048,576 字节。

查询使用参数绑定，ASCII 与多字节文本分别按相同字节数生成。[列类型原始结果](payload-types.json)

两轮并发初始化对照使用 documentation-llm 的原生会话接口，每轮 8 个客户端。

| 后端 | 空库两轮成功数 | 先串行初始化两轮成功数 |
|---|---:|---:|
| sqlite | 1, 4 | 8, 8 |
| matrixone | 1, 3 | 8, 8 |

两种后端都复现了空库并发建表竞态。业务初始化完成后的写入均通过。[并发初始化对照](schema-startup-comparison/report.json)

Inspect AI 的原始 64 客户端档记录了查询超时。用同一接口预先建立连接后再计时，sqlite 核对 512/512 次，读取 p95 为 17.77 ms，matrixone 核对 512/512 次，读取 p95 为 66.60 ms。两组数据反映了不同的连接生命周期，超时原因仍需单独归因。[读取对照](preopened-readers/report.json)

z3-Agent 首轮容量测试中，应用在 4,096 次保存后正常返回。独立 SQL 连接查到 4,093 个会话，另有 3 个标识未读回完整问答。日志显示应用吞掉了建表异常。适配后在接收请求前初始化消息表，通过一个事务保存每轮问答，并向调用方返回写入异常。修正后重新从空库加载，容量档的 8,192 个会话均由新进程读回并核对双方角色与正文。[首次写入回执与实存对照](z3-original-receipts.json)

需要宽列复测的 45 个项目中，已有 45 个通过。每个通过的项目都经业务接口按 1、2、4 并发写入约 128 KiB 的输入，再由新进程逐条校验全部 7 条记录。按输入增长实测定位所需扩容的列。TinyCTX 使用该列的全文索引，额外通过业务接口核对修改前已写入的记录仍然可搜索。SQL 与失败日志按项目保存。[逐项目迁移 SQL 与结果](width-migrations.csv)

## 测试口径

每个项目都通过其程序代码的业务接口运行。测试范围在表中逐项注明。模型、用户数据、图像和嵌入使用本地合成样本。涉及模型的项目以存储、查询和过滤为测试对象。AiMemo 和 SmartImager 将输入转换为 16 维向量，Paperless 的分块映射使用内容摘要。这些用例的输入字节数与数据库中单条向量或摘要的大小不同。

每个项目使用独立数据库。读、写和混合测试按并发 1 至 128 逐档增加，在错误、吞吐趋稳或客户端上限处停止，随后按最佳无错误混合档持续采样 8 秒。容量测试从 32 个业务对象开始翻倍，逐条保留已确认写入的标识。达到 40 秒插入窗口后完成当前档，最多测试 8,192 个对象。这里给出的容量是已验证量，绝对上限仍未测得。

每档吞吐以成功完成的一次业务操作为单位，一次操作可能执行多条 SQL。峰值取无错误的实测档位。宿主机 CPU 配额为 4 核，内存限额为 16 GiB。不同业务的操作成本、存储表数及应用内串行化程度不同。

## 项目明细

| 项目 | 实测业务 | 并发写入后读回 | 容量读回 | 错误操作数 | 读 / 写 / 混合峰值（业务操作/秒） | 证据 |
|---|---|---:|---:|---:|---|---|
| [0xemmkty/QuantMuse](https://github.com/0xemmkty/QuantMuse/tree/f86ede35a81830ab6aded9dc745eb291ccd3efe1) | 写入研究文档及嵌入，核对正文、元数据、向量维度以及集合内相似度。 | 943 | 4,096 | 0 | 262.9 / 51.7 / 86.0 | [用例与记录](../projects/quantmuse/runs/653f8bce) |
| [ACDD49967/TRPG-AI-DM](https://github.com/ACDD49967/TRPG-AI-DM/tree/4dd09a552b5801be5570bd3cec374c0a24d084ec) | 通过知识库向量缓存合并同一分块的稠密和稀疏嵌入并核对两个分量。 | 386 | 1,024 | 0 | 45.8 / 18.4 / 26.9 | [用例与记录](../projects/trpg/runs/0cde134f) |
| [aidanvidal/AI-RPG-Game](https://github.com/aidanvidal/AI-RPG-Game/tree/cc2ebd1f7c9fa13a590efa53fb10e501da9cfe98) | 创建游戏用户及角色，持久化叙事助手消息，检查角色和发言标记。 | 878 | 2,048 | 0 | 95.1 / 42.5 / 62.8 | [用例与记录](../projects/airpg/runs/cdd725d5) |
| [alibaizhanov/mengram](https://github.com/alibaizhanov/mengram/tree/691ab00107ca326a18e53ea078c4c53e6600c956) | 离线嵌入 Markdown 块，核查一个实体内两个分块的排序、内容以及真实存储的向量。 | 3,158 | 8,192 | 0 | 1569.0 / 133.4 / 346.6 | [用例与记录](../projects/mengram/runs/09a2bbe6) |
| [amd/gaia](https://github.com/amd/gaia/tree/8aee4b80d88a29aedddcd9ebfc1285b4dabf0623) | 创建用户目标、加入子任务，独立重连校验目标状态、优先级、子任务关系和描述。 | 1,128 | 4,096 | 0 | 400.1 / 58.3 / 91.3 | [用例与记录](../projects/gaia/runs/af5c8dbe) |
| [Ant1-dote/Corsie](https://github.com/Ant1-dote/Corsie/tree/ffc7eef5bb5919dd94028626b64d56a3e3f0ccdd) | 创建桌面对话，保存带元数据的消息，重新查询会话。 | 1,202 | 4,096 | 0 | 157.5 / 70.3 / 95.6 | [用例与记录](../projects/corsie/runs/a10c8dd4) |
| [ashser004/Ollama-UI](https://github.com/ashser004/Ollama-UI/tree/083d23eb20f51d7a30b9e426b3f6d8e30c240ff7) | 对话、模型标签和图像附件索引的持久化与重连查询。 | 1,161 | 4,096 | 0 | 164.9 / 69.3 / 87.4 | [用例与记录](../projects/ollamaui/runs/4d072267) |
| [BiranSama/ReNovel-AI](https://github.com/BiranSama/ReNovel-AI/tree/eb990dbfca35a9b11a1fc08b74fa87a92c60d376) | 按章节保存两条正文和正交向量；通过项目实际内积排序和章节过滤核查首条结果。 | 2,016 | 8,192 | 0 | 685.0 / 101.0 / 163.3 | [用例与记录](../projects/renovel/runs/4c4d5229) |
| [bludnov/AuraMind_bot](https://github.com/bludnov/AuraMind_bot/tree/f71bdbb8a4c78a12123f1f0f64931d683b0f743c) | 持久化聊天用户和机器人回应并核对历史记录。 | 945 | 4,096 | 0 | 193.1 / 76.3 / 78.8 | [用例与记录](../projects/auramind/runs/90616543) |
| [cosmiciron/GPT4People](https://github.com/cosmiciron/GPT4People/tree/090af2bc247260c2de52b93ab629ad8c575ce7dd) | 助手记忆变更历史保留修改前内容、修改后内容、事件和时间。 | 3,036 | 8,192 | 0 | 797.2 / 219.4 / 224.4 | [用例与记录](../projects/gpt4people/runs/c0d00cae) |
| [CyrilPeng/KokoroMemo](https://github.com/CyrilPeng/KokoroMemo/tree/63d183df35efe6d1ab20714f25b2b85125619e04) | 记忆 upsert 两条正交向量，按用户过滤并对照余弦距离、正文与 ID。 | 1,776 | 4,096 | 0 | 702.1 / 116.8 / 139.4 | [用例与记录](../projects/kokoro/runs/2a7c75e7) |
| [danyQe/codebase-mcp](https://github.com/danyQe/codebase-mcp/tree/9622399ba2b4ae90c66c2095009dbe789cc9354b) | 经 FAISS 检索 384 维代码向量；经数据库按命中的索引读回函数签名、行号和 docstring。 | 651 | 2,048 | 0 | 52.0 / 35.1 / 39.3 | [用例与记录](../projects/codebasemcp/runs/a7079e61) |
| [domhofer/mlx-runner](https://github.com/domhofer/mlx-runner/tree/abab42d87e7fc8dd0e94599de95df1051d621339) | 保存本地模型应答与推理元数据，重新加载会话。 | 1,389 | 4,096 | 0 | 161.1 / 72.0 / 94.1 | [用例与记录](../projects/mlxrunner/runs/dcf269d2) |
| [dragon1086/prism-insight](https://github.com/dragon1086/prism-insight/tree/373b448f40adace254c34bcd45c7eabc048416aa) | 写入行情助手合成新闻标题与证券标签，按标签、字面关键词和时间检索并核对标签顺序。 | 577 | 1,024 | 0 | 153.8 / 25.1 / 49.5 | [用例与记录](../projects/prism/runs/22741a01) |
| [Ebimsv/AITutorAgent](https://github.com/Ebimsv/AITutorAgent/tree/09fdd6722f1e73f1179c997b2a9433a44758ee44) | 创建学习会话，追加学习消息，按会话读取角色、消息类型和文本。 | 1,413 | 4,096 | 0 | 192.3 / 81.3 / 109.0 | [用例与记录](../projects/aitutor/runs/908d6bcd) |
| [elara-labs/code-context-engine](https://github.com/elara-labs/code-context-engine/tree/75071156e08a145fab17c8ce30bb5f418286f434) | 一次事务写入两个函数节点和调用边，使用项目的邻居查询验证边类型及目标属性。 | 1,648 | 4,096 | 0 | 494.3 / 80.9 / 135.4 | [用例与记录](../projects/codegraph/runs/584ee3f6) |
| [ferariz/skygent](https://github.com/ferariz/skygent/tree/8565ef7e9609982a421a18967f6665b096905571) | 保存天气助手注册步骤与结构化参数，重连读取步骤、键和数据。 | 7,141 | 8,192 | 0 | 800.4 / 379.8 / 526.3 | [用例与记录](../projects/skygent/runs/4fb9b848) |
| [fiyo/DBCheck](https://github.com/fiyo/DBCheck/tree/9c8cac4ca3d8cb25eec4102cab4bcf12e0492915) | 写入文档的两个分块，按领域过滤并验证相似度、分块来源和顺序。 | 1,417 | 4,096 | 0 | 196.6 / 55.2 / 98.3 | [用例与记录](../projects/dbcheck/runs/2003bdbc) |
| [Gsn00/api-chatbot-devcareer](https://github.com/Gsn00/api-chatbot-devcareer/tree/0cae737d0a35da500a21d9ac4e3c62a4a3979dca) | 异步会话工厂写入用户消息，并通过独立事件循环读取。 | 968 | 2,048 | 3 | 67.3 / 63.8 / 61.1 | [用例与记录](../projects/devcareer/runs/2429092d) |
| [homelab-00/TranscriptionSuite](https://github.com/homelab-00/TranscriptionSuite/tree/541bde94cbd38b51ca79d01faddec0ba9764809c) | 音频笔记的配置档案 DAO，按上游迁移 008 建表，核查配置字段、描述及对外投影。 | 2,018 | 8,192 | 0 | 180.6 / 154.6 / 178.4 | [用例与记录](../projects/transcription/runs/60e913fe) |
| [Iodine98/dora-back](https://github.com/Iodine98/dora-back/tree/e190c022d1894b48b8b516ba7b636842eb22742a) | 自定义持久化模型存储带时间戳的结构化消息，按会话读取消息类型和正文。 | 1,237 | 2,048 | 3 | 82.9 / 85.4 / 82.1 | [用例与记录](../projects/dora/runs/350bdc1e) |
| [itshen/alice_ai](https://github.com/itshen/alice_ai/tree/b63ef2fb21977c3af81d6e83edacef65a241903b) | 模型会话工具调用记录的创建和 JSON 参数回读。 | 1,304 | 4,096 | 0 | 211.9 / 78.5 / 106.1 | [用例与记录](../projects/alice/runs/1da6adbe) |
| [itzpingcat/TinyCTX](https://github.com/itzpingcat/TinyCTX/tree/f1b27e12cc93397b66408b30501d7df058263483) | 通过工具注册表写入嵌入和帮助文本；结合内容摘要失效检测和全文检索唯一词核对工具名。 | 1,639 | 4,096 | 0 | 151.9 / 145.1 / 93.4 | [用例与记录](../projects/tinyctx/runs/7234b832) |
| [Julez071/Confidant](https://github.com/Julez071/Confidant/tree/9339644ae99ccf53b6ae67395e0a3b8a580021ca) | 助手文件库用合成密钥加密、覆写并解密读回文档。 | 1,702 | 4,096 | 0 | 208.2 / 80.3 / 108.9 | [用例与记录](../projects/confidant/runs/3151ec14) |
| [junyang168/smart-answer](https://github.com/junyang168/smart-answer/tree/5cf1a858d0335ca3b750e349f2d451e7b1b7bb33) | 经问答助手的短期窗口写入问题和答案，重新构造业务对象后核对顺序和角色。 | 756 | 1,024 | 3 | 56.8 / 45.0 / 47.1 | [用例与记录](../projects/smartanswer/runs/b2035274) |
| [Jzy258/canteen-recommendation-agent](https://github.com/Jzy258/canteen-recommendation-agent/tree/13cbf44a4ae5f6b97de484b626a756852ac49321) | 餐食推荐的菜品目录 DAO；新建菜品、按主键和名称检索，重连核查营养值、菜价和口味描述。 | 2,047 | 8,192 | 0 | 87.8 / 139.9 / 95.4 | [用例与记录](../projects/canteen/runs/58d35355) |
| [kevinArgueta96/documentation-llm](https://github.com/kevinArgueta96/documentation-llm/tree/6f02571aa04b316aff15cde3e011aedc773af9fc) | 通过文档助手会话工厂追加并检索人类消息。 | 801 | 2,048 | 3 | 60.7 / 57.5 / 62.9 | [用例与记录](../projects/docllm/runs/d3802ad5) |
| [KevinMoonLab/Nexarag](https://github.com/KevinMoonLab/Nexarag/tree/0aab230712e182ded75f7190d4b8af2199c10313) | 通过项目会话工厂记录两轮问答，再从摘要 API 核实会话、条数和首末发言。原版 SQLite 仅重定向其绝对文件路径。 | 808 | 2,048 | 3 | 46.2 / 46.4 / 47.9 | [用例与记录](../projects/nexarag/runs/4af416a7) |
| [lee-fuhr/memeta](https://github.com/lee-fuhr/memeta/tree/610fff2df6dbcd11aecd19f54faaba74e453ef65) | 写入记忆质量反馈，按会话上下文查询并复核记忆 ID、评价与原文。 | 800 | 2,048 | 0 | 60.7 / 45.3 / 51.9 | [用例与记录](../projects/memeta/runs/6635e778) |
| [leotangcw/AIE](https://github.com/leotangcw/AIE/tree/337842b029884f5906c0e6e43dd583b1fad1f77e) | 存储旧版向量接口的文本、两维离线嵌入及元数据，按来源检索并复核相似度。 | 1,277 | 4,096 | 0 | 195.1 / 87.6 / 99.4 | [用例与记录](../projects/aie/runs/188483e0) |
| [li-xiu-qi/Smartlmager](https://github.com/li-xiu-qi/Smartlmager/tree/106e70b515ee17ca20d4941ccfb99174c92f5bd4) | 为合成图像写入 16 维浮点嵌入，通过原生余弦检索核实最近邻 image_id 和分数。参照后端为 sqlite-vec。 | 2,291 | 8,192 | 0 | 202.6 / 153.0 / 162.9 | [用例与记录](../projects/smartimager/runs/b5470f3c) |
| [LiuJiaxuan1024/AiMemo](https://github.com/LiuJiaxuan1024/AiMemo/tree/2655aa73b1cb350699918a7f8c3907783b425ec0) | 笔记分块的 16 维嵌入批量 upsert 和原生 L2 最近邻查询，检查零距离、命中 ID 及重连一致性。 | 992 | 4,096 | 0 | 84.1 / 67.3 / 77.6 | [用例与记录](../projects/aimemo/runs/2e717dfd) |
| [mindroom-ai/mindroom](https://github.com/mindroom-ai/mindroom/tree/37a7ee80ac97391ccd683c4f4c812f9b28a852de) | 创建房间通话、记录语音、结束通话后重连核查语音文本和说话人。 | 874 | 2,048 | 0 | 79.6 / 38.5 / 52.5 | [用例与记录](../projects/mindroom/runs/137fad23) |
| [msranjana/Nutsy_VA](https://github.com/msranjana/Nutsy_VA/tree/b241e74768b743bc8f346a8e7b4c4e11e69776ee) | 语音助手消息写入及按会话读取角色、原文。 | 2,304 | 8,192 | 0 | 198.3 / 168.2 / 170.8 | [用例与记录](../projects/nutsy/runs/a39c34ef) |
| [MustansirZia/slack-beam](https://github.com/MustansirZia/slack-beam/tree/6c893cb29b95d29446886544193679fb706f5038) | Slack 助手会话工厂的消息保存和重载。 | 716 | 2,048 | 3 | 57.0 / 54.1 / 49.6 | [用例与记录](../projects/slackbeam/runs/264c69bd) |
| [nalamap/nalamap](https://github.com/nalamap/nalamap/tree/1a82c581cbe447d3fdbdc53bfaef3be45c3e2eab) | 存储地理标签和离线嵌入，按 L2 最近邻与最小使用次数查询并核对地图标签说明。 | 789 | 4,096 | 0 | 64.8 / 52.7 / 65.6 | [用例与记录](../projects/nalamap/runs/793bb325) |
| [Namronaldo08102004/CSC15105-ViInfographicsVQA](https://github.com/Namronaldo08102004/CSC15105-ViInfographicsVQA/tree/c60b3c4237cab1cc50de695c6ea333afb8daf93c) | 视觉问答记录中写入合成图像字节并校验问句及原图。 | 1,745 | 4,096 | 0 | 209.2 / 89.7 / 113.3 | [用例与记录](../projects/viqa/runs/2f2afecb) |
| [paperless-ngx/paperless-ngx](https://github.com/paperless-ngx/paperless-ngx/tree/fc2c32d2b2654318d52a0262d2cb6f3a7e56f7c3) | 文档 AI 索引的关系表层；按文档批量插入两个基于内容的分块 ID，验证文档归属、变更标记和重连回读。 | 1,685 | 8,192 | 0 | 194.3 / 117.5 / 144.5 | [用例与记录](../projects/paperless/runs/79ecf4d3) |
| [Paul-Appleby/Quote-Agent](https://github.com/Paul-Appleby/Quote-Agent/tree/3138af1efaf97a86f2fd37853e52eea46d97f1ca) | 创建合成客户报价会话并按客户查询销售助手的消息。 | 1,417 | 4,096 | 0 | 174.6 / 76.1 / 100.4 | [用例与记录](../projects/quote/runs/04f78be9) |
| [PromtEngineer/localGPT](https://github.com/PromtEngineer/localGPT/tree/34f3107f56a88203859092312231b945a711c619) | 持久化文档问答消息，校验会话消息数与检索来源元数据。 | 1,118 | 2,048 | 0 | 73.9 / 68.7 / 74.7 | [用例与记录](../projects/localgpt/runs/4ba3c25f) |
| [qualixar/superlocalmemory](https://github.com/qualixar/superlocalmemory/tree/865a6df33ff9a12a18cb016943764e4dc48c2b09) | 以内容、模型和参数组成的键覆写派生缓存，校验模型间隔离及原始字节。 | 2,238 | 8,192 | 0 | 1415.7 / 122.7 / 206.3 | [用例与记录](../projects/supermemory/runs/6889bab3) |
| [RakeshGanapathy/enterprise-rag-assistant](https://github.com/RakeshGanapathy/enterprise-rag-assistant/tree/b9a5597a904d56d974b4ada5c9eb1e88bd57abb3) | PostgreSQL 原版与 MatrixOne 逐轮对照，核对对话顺序、问答角色、所有者和最近上下文窗口。 | 1,591 | 8,192 | 0 | 139.0 / 127.3 / 125.0 | [用例与记录](../projects/enterpriserag/runs/099eb374) |
| [raoankitdev/properties.ai](https://github.com/raoankitdev/properties.ai/tree/fe4946bf53750986f9ca4ad960e68c06a769c3f1) | 通过房产助手原有会话工厂追加和读取聊天历史。 | 812 | 2,048 | 3 | 55.7 / 57.9 / 53.3 | [用例与记录](../projects/properties/runs/22951751) |
| [SuleymanKilincc/Halcyon](https://github.com/SuleymanKilincc/Halcyon/tree/3bb439c89f5c57d5269714c99d0303987b8f4f27) | 通过离线语音助手的会话管理器保存消息并按会话回查。 | 2,965 | 8,192 | 0 | 730.3 / 134.0 / 207.1 | [用例与记录](../projects/halcyon/runs/b5de4be2) |
| [tcabrera23/rag-programming-tutor](https://github.com/tcabrera23/rag-programming-tutor/tree/b3f0d0e7d05948f157080b68c610418d0db83f2f) | 创建编程辅导会话，保存附件属性和对话正文，按会话回读。 | 1,094 | 4,096 | 0 | 188.9 / 68.2 / 101.4 | [用例与记录](../projects/ragtutor/runs/bd3485c6) |
| [UKGovernmentBEIS/inspect_ai](https://github.com/UKGovernmentBEIS/inspect_ai/tree/a1057c1b3ade0a1ffe60b9f697da5fb5a4a20dc1) | 通过评测工具原生键值存储对同一评测状态连续写入、覆盖并重连读取。 | 8,122 | 8,192 | 14 | 3880.7 / 403.4 / 751.5 | [用例与记录](../projects/inspecteval/runs/b1015523) |
| [vardhin/RagAI](https://github.com/vardhin/RagAI/tree/0a0db1635ace9adca2d88216928a1a5228315878) | 按用户写入两个文档分块，验证向量检索结果、归属、正文与排序。 | 1,575 | 4,096 | 0 | 177.2 / 109.2 / 103.3 | [用例与记录](../projects/ragai/runs/1b9f3ebc) |
| [VictorLopes/LocalEnglishTutor](https://github.com/VictorLopes/LocalEnglishTutor/tree/6cd697b05b0d56112c5c92ea1d1cd7f17a6d9dee) | 按英语水平创建练习会话并核对学员角色和原文。 | 4,348 | 8,192 | 0 | 1737.8 / 246.4 / 350.6 | [用例与记录](../projects/englishtutor/runs/e67ebc69) |
| [yo-WASSUP/Good-Interpreter](https://github.com/yo-WASSUP/Good-Interpreter/tree/8341bfa1ab6bebd0c3f9a4542814d9832941fc36) | 写入并读取双语会议翻译，核对方向、序号和译文。 | 932 | 4,096 | 0 | 196.2 / 62.8 / 93.8 | [用例与记录](../projects/interpreter/runs/9b7515ea) |
| [zlvnt/z3-Agent](https://github.com/zlvnt/z3-Agent/tree/6ec280d47fb4b0c567fff7b7883584688877d6b0) | 通过 Telegram 记忆服务保存问答对，重连核对上下文中用户和机器人的角色。 | 1,489 | 8,192 | 0 | 128.1 / 108.6 / 121.5 | [用例与记录](../projects/z3agent/runs/0212620a) |

## 在当前测试机复跑

以下命令会读取已核验的源码快照，使用同一个已固定版本的本机 MatrixOne，并在独立数据库和输出目录重跑。将 `aimemo` 换成项目证据路径中的目录名即可。

```bash
cd /workspace/mo-ai-150
/workspace/mo-ai-dec/current-batch/toolkit-venv/bin/python bench/replay_snapshot.py aimemo
```

归档中的 `SHA256.json` 可用于逐文件校验。工作区保留了数据库实例、Python 环境以及源构建目录。


[项目与源码 CSV](projects.csv) · [按档位下载 CSV](load-levels.csv) · [证据核验 JSON](audited.json) · [构建身份](live-build.json) · [环境与依赖](runtime-inventory.json) · [仓库去重依据](previous-repository-ids.json)
