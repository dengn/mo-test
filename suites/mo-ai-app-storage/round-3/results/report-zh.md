# 第三轮 MatrixOne 实测 · 新增 50 个 AI 项目的业务存储

截至 2026-12-03T04:34:32.405964+00:00，已核验 **50/50** 个新增项目。与前两轮 150 个仓库的 GitHub 数字 ID 交集为零。每个项目的开源许可证、应用源码和 README 都按提交固定。

本批使用官方 main 提交 `66002aa3fd0759485f1e2d3cf25c239d46ca2214` 的源码构建。运行二进制的 SHA-256 为 `fbc16ae732a380f7fd6d3d45a8a741a29cdd1a3684f0a15954bff9c537fb8ade`。SQL 返回的 Git 提交前缀、构建时间戳和运行进程已核对。

独立进程逐项读回了并发测试中确认写入的 209,839 个业务对象，以及独立容量测试中的 303,104 个业务对象。同一个项目的重复运行只计一次。在最终采用的这 50 次运行中，并发或容量阶梯记录错误的项目有 0 个。初版适配的失败记录另行保存在各项目目录。

最终采用的运行共记录 1,314 个负载档位。2 个项目实际运行到 128 并发，29 个项目在容量档写入并逐项读回 8,192 个业务对象。其余项目的停止原因和每档耗时见[档位 CSV](load-levels.csv)。

## 实测边界

在横向可比的功能用例中，4 个项目出现参考后端接受、MatrixOne 初版适配拒绝的输入大小。详细记录保留输入字节、成功输出摘要和首个错误。

本轮已完成真实前置对照的候选有 51 个，独立深测计入其中 50 个。对适配的主存储模块去掉注释与文档字符串后，也与可取得的前两轮 229 个 Python 模块语法树做了比对。本轮未发现完全相同的主模块。[去重记录](source-review.json)

需要宽列复测的 4 个项目中，已有 4 个通过。每个通过的项目都经业务接口按 1、2、4 并发写入约 128 KiB 的输入，再由新进程逐条校验全部 7 条记录。按输入增长实测定位所需扩容的列。扩列后再次读回迁移前写入的两条记录。SQL 与失败日志按项目保存。[逐项目迁移 SQL 与结果](width-migrations.csv)

另有 50 个项目完成大小消息混合负载。每项使用 1、4、8 个并发客户端交错提交 1、16、128 KiB 业务输入。每项的 29 个写后读结果分别与 SQLite 和另一个 MatrixOne 读回进程核对。[逐项对照结果](size-audit.json)

ChiKen 将消息序列化后写入默认 TEXT 列。ASCII 输入从 65,400 增至 65,401 个字符，序列化长度从 65,535 增至 65,536 字节。数据库返回列宽错误，应用捕获异常并正常返回，独立 SQL 连接查到 0 行。列迁移至 MEDIUMTEXT 后，同一消息可以存取。[逐次探测及中英文边界](chiken-boundary/report.json)

另在原适配上验证了一个应用补丁，将写入异常传回调用方。窄列上的调用收到了错误码 1406，扩列后的同一输入由新进程完整读回。[补丁及独立读回](chiken-boundary/fix.json)

Couvbat/Jarvis 的连接初始化会重复执行建表语句。同时有业务读写时，8, 8, 4 等并发档记录到了 20706 锁冲突。将每个进程对每个目标库的初始化限制为一次，再按相同协议测试，并发和容量档分别完整读回 4,735 和 8,192 个会话，负载阶梯未再报错。[两次运行及异常位置](jarvis-schema-comparison.json)

Lasagna 的初版适配在新进程里先检查 SQLite 文件，路径不存在就返回缓存未命中。独立 SQL 连接逐项校验，原库中 2,112 个已确认写入的键和值全部正确。将该检查改为直接访问目标库后，重新运行的容量档读回了 8,192 条。[首次读回失败与独立 SQL 核对](lasagna-cold.json)

RAG Harness 首次运行完成 32 客户端的读档后，319 秒没有完成下一档。停止该客户端进程并保留其日志。将初始化限制为每进程每库一次、单语句连接改用自动提交后，重新完整读回了并发档的 16,843 条及容量档的 8,192 条。两项调整一并复测，单一根因尚未区分。[首轮停止记录](../projects/ragharness/runs/00c0b871/shared/stalled-load.json)


## 测试口径

每个项目都通过其程序代码的业务接口运行。测试范围在表中逐项注明。业务输入采用本地合成文本或确定性生成的向量。嵌入缓存的适配按实际读回向量的 float32 字节摘要核验。功能档的输入字节数与应用序列化后的列宽可能不同。本轮测量应用的存储路径，模型推理耗时不在这些吞吐数字内。

每个项目使用独立数据库。读、写和混合测试按并发 1 至 128 逐档增加，在错误、吞吐趋稳或客户端上限处停止，随后按最佳无错误混合档持续采样 8 秒。容量测试从 32 个业务对象开始翻倍，逐条保留已确认写入的标识。达到 40 秒插入窗口后完成当前档，最多测试 8,192 个对象。这里给出的容量是已验证量，绝对上限仍未测得。

每档吞吐以成功完成的一次业务操作为单位，一次操作可能执行多条 SQL。峰值取无错误的实测档位。宿主机 CPU 配额为 4 核，内存限额为 16 GiB。不同业务的操作成本、存储表数及应用内串行化程度不同。

## 项目明细

| 项目 | 实测业务 | 并发写入后读回 | 容量读回 | 错误操作数 | 读 / 写 / 混合峰值（业务操作/秒） | 证据 |
|---|---|---:|---:|---:|---|---|
| [0402anhhuy/RAG-Chatbot](https://github.com/0402anhhuy/RAG-Chatbot/tree/e8cefcedbda1544a45f7312fd49f28c540a6e43e) | 按块校验和与命名空间批量存取嵌入，逐分量核对长度和摘要。 | 4,435 | 8,192 | 0 | 1027.6 / 228.8 / 368.0 | [用例与记录](../projects/ragchatbot/runs/447bc191) |
| [13-pieces-teen/PolyUQuest](https://github.com/13-pieces-teen/PolyUQuest/tree/11f88e6ce1fe27e564495f1f8423b888c1003165) | 校园检索问答保存模型响应和 token 使用量，按模型参数回读。 | 13,332 | 8,192 | 0 | 2591.2 / 864.8 / 1102.4 | [用例与记录](../projects/polyuquest/runs/5c97b060) |
| [AgenticEconLab/agentic-econ-lab](https://github.com/AgenticEconLab/agentic-econ-lab/tree/6e8e99d7b5e39bad2ecc5536a82974ac97831cc0) | 经济研究文献库保存摘要、作者与年份，再按文献 ID 查询。 | 9,531 | 8,192 | 0 | 1859.4 / 618.4 / 775.7 | [用例与记录](../projects/econlab/runs/ec73902c) |
| [ALFAar7/ollama-notebook-ai](https://github.com/ALFAar7/ollama-notebook-ai/tree/192cf33c6b82ddb58563c1aa63c25eaa57c71855) | 翻译笔记分块、译文、嵌入和来源元数据。 | 2,379 | 8,192 | 0 | 187.6 / 177.2 / 174.3 | [用例与记录](../projects/ollamanotebook/runs/afb4d290) |
| [Andrew123s/Remoir](https://github.com/Andrew123s/Remoir/tree/b61c878e89b1edeb791f682d220b86438b057044) | 研究助手存入文档分块，按向量条目标识联查来源和页码。 | 1,672 | 4,096 | 0 | 672.3 / 81.1 / 137.3 | [用例与记录](../projects/remoir/runs/f5d787e7) |
| [AP3X-Dev/AG3NT](https://github.com/AP3X-Dev/AG3NT/tree/1803d52c946b76c5ec7ec49fa7298b6664be8d0d) | 本地智能体缓存模型嵌入，由内容键读回，核对浮点向量。 | 2,519 | 8,192 | 0 | 157.2 / 189.9 / 149.8 | [用例与记录](../projects/ag3nt/runs/95b6ff46) |
| [ArrivedAditya/soul](https://github.com/ArrivedAditya/soul/tree/8f6593bff18e97899e0674dae0cd4cd281be8abf) | 按记忆编号核对内容、记忆类型和来源。 | 7,990 | 8,192 | 0 | 1841.5 / 469.0 / 765.1 | [用例与记录](../projects/soul/runs/bb9f3904) |
| [Asandhu402/Aman](https://github.com/Asandhu402/Aman/tree/562e64fb631e0999a7c0ab5160a5d5e71d362799) | 桌面助手会话标题和消息保存，按会话核验角色。 | 1,112 | 2,048 | 0 | 170.1 / 66.5 / 103.4 | [用例与记录](../projects/aman/runs/d6760154) |
| [bwarzecha/knowledge-server](https://github.com/bwarzecha/knowledge-server/tree/4310058b77fe63ebd2e35b399df32700fa0625e2) | 知识库按模型名和内容哈希检索浮点嵌入。 | 1,914 | 8,192 | 0 | 90.1 / 158.3 / 129.9 | [用例与记录](../projects/knowledge/runs/141fddd2) |
| [CodeGeniusDev/AION](https://github.com/CodeGeniusDev/AION/tree/e675cfe7d97dc08847909b0e6f612b8a6949c0f6) | 多智能体助手分别持久化用户和任务回复，核验任务归属。 | 1,486 | 4,096 | 0 | 435.5 / 75.0 / 122.1 | [用例与记录](../projects/aion/runs/cb5e5f4d) |
| [Concyclics/GraphMem](https://github.com/Concyclics/GraphMem/tree/3e267f997ffa3634244be0552080330f77c6d3e1) | 查询嵌入批量写入，检查命中和缺失键与浮点向量。 | 2,239 | 8,192 | 0 | 144.0 / 175.0 / 151.8 | [用例与记录](../projects/graphmem/runs/57e83e4e) |
| [Couvbat/Jarvis](https://github.com/Couvbat/Jarvis/tree/28e19c77df6e117f4a58ebae2fb6e87d0e34806a) | 本地语音助手的对话生命周期和结构化历史。 | 4,735 | 8,192 | 0 | 1905.5 / 230.8 / 384.9 | [用例与记录](../projects/cjarvis/runs/1abec85f) |
| [Cyril-36/Interview-Eval](https://github.com/Cyril-36/Interview-Eval/tree/988b8b8c697d7ef4ddf6639cd75d7af84ef962f9) | 面试评估缓存保存评分和解释，校验评估维度隔离。 | 3,236 | 8,192 | 0 | 476.9 / 193.9 / 248.2 | [用例与记录](../projects/interview/runs/2faa089c) |
| [Dev-serpent/Project_Fiona](https://github.com/Dev-serpent/Project_Fiona/tree/7eef8cd63138638cca01856678999e0e014633c4) | 角色会话恢复，校验消息的模型、个性与 token 计数。 | 1,151 | 4,096 | 0 | 655.7 / 60.8 / 101.2 | [用例与记录](../projects/fiona/runs/51480853) |
| [Disorn1998/PERSONAL-BOT](https://github.com/Disorn1998/PERSONAL-BOT/tree/61c5a08e5b20e169208781e05f68f662e85ac6a8) | 角色助手按人格创建话题并保存带元数据的回复。 | 4,246 | 8,192 | 0 | 2153.4 / 250.8 / 351.6 | [用例与记录](../projects/personalbot/runs/cfad9f1e) |
| [dolev31/lasagna](https://github.com/dolev31/lasagna/tree/11f3b14d4dd105f5fd2b5f8c1889db39e559fca7) | 评估实验按平台、随机种子和提示键重放模型结果。 | 2,441 | 8,192 | 0 | 198.2 / 163.7 / 163.9 | [用例与记录](../projects/lasagna/runs/301be75c) |
| [franklinbaldo/perquire](https://github.com/franklinbaldo/perquire/tree/a11141cca28c4f383f28d95c4f0bb20577d3a832) | 法律检索助手完整回放模型、提示与采样参数对应的回答。 | 9,512 | 8,192 | 0 | 1111.7 / 628.9 / 728.9 | [用例与记录](../projects/perquire/runs/f927186a) |
| [HieuNTg/STORYFORGE](https://github.com/HieuNTg/STORYFORGE/tree/4b4d184d50a5d2742dbd2ac24373418aae9d24e2) | 故事生成器持久化模型键和二进制嵌入，比较完整向量。 | 13,665 | 8,192 | 0 | 2987.6 / 683.9 / 1108.8 | [用例与记录](../projects/storyforge/runs/0a7b10b7) |
| [Jcstack/ashare-ai-analyst](https://github.com/Jcstack/ashare-ai-analyst/tree/162f8ffdbe21df00736a0ccd9f726a17b8339185) | 金融分析助手按股票代码、类别、来源核对分析记忆。 | 1,988 | 8,192 | 0 | 193.5 / 159.9 / 134.4 | [用例与记录](../projects/ashare/runs/96c53bed) |
| [jwardwell7077/agent-audiobook-maker](https://github.com/jwardwell7077/agent-audiobook-maker/tree/d1b5df9622d8e20abf0a1c28c3d066e228aea46a) | 有声书注释按人物表、片段位置和模型缓存说话角色结果。 | 4,859 | 8,192 | 0 | 1060.2 / 246.2 / 370.6 | [用例与记录](../projects/audiobook/runs/637faf4e) |
| [kryzhh/mockingbird](https://github.com/kryzhh/mockingbird/tree/79e27dccb00fc3e77f9fc9f023672790287ee403) | 带来源引用的问答消息写入和重载。 | 1,375 | 4,096 | 0 | 202.5 / 76.4 / 106.5 | [用例与记录](../projects/mockingbird/runs/11d3dce8) |
| [LoveElysia1314/dualign](https://github.com/LoveElysia1314/dualign/tree/dcb9008d0aa0db2bf6291b281b54639fb81daced) | 双语句子对齐缓存保存模型、文本哈希及浮点数组。 | 14,730 | 8,192 | 0 | 2274.8 / 818.5 / 1244.7 | [用例与记录](../projects/dualign/runs/bcc803ab) |
| [mahmoudimus/simba](https://github.com/mahmoudimus/simba/tree/da7d351eb9961d3f64853bc6e53b45dbdb690502) | 记忆服务以模型、检索前缀和内容共同定位向量。 | 9,652 | 8,192 | 0 | 358.0 / 737.8 / 595.9 | [用例与记录](../projects/simba/runs/c4dabf4c) |
| [Matheussoranco/I.S.A.A.C](https://github.com/Matheussoranco/I.S.A.A.C/tree/e3586681eb9a8896d8b2fe6e71cacc701cec514e) | 神经符号智能体会话问答，核对角色顺序和正文。 | 310 | 1,024 | 0 | 55.5 / 14.4 / 22.6 | [用例与记录](../projects/isaac/runs/0375b644) |
| [maxshushanikov/voxentia-assistant](https://github.com/maxshushanikov/voxentia-assistant/tree/362123cfa58cf6e9b801c324c5cb9f962368ad5d) | 本地虚拟助手的文本嵌入缓存，跨进程还原二进制向量。 | 4,662 | 8,192 | 0 | 1074.4 / 246.4 / 376.1 | [用例与记录](../projects/voxentia/runs/0557291e) |
| [mdshzb04/Forge](https://github.com/mdshzb04/Forge/tree/626afb09b28646abf5e09025a713944475a9ed61) | 代码上下文优化器按模型及版本批量保存嵌入，并检查未命中项。 | 841 | 2,048 | 0 | 59.5 / 51.8 / 56.3 | [用例与记录](../projects/forge/runs/d9a6e2a8) |
| [MidnaAlfort/EventPhotoSorter](https://github.com/MidnaAlfort/EventPhotoSorter/tree/1dd11b136e4edac70dff799d2caac90a7ac8ef57) | 活动照片整理器保存命名空间内的结构化识别结果。 | 605 | 1,024 | 0 | 33.6 / 38.6 / 36.5 | [用例与记录](../projects/photosorter/runs/a1122d8c) |
| [mindu2kk/TruyenKieuChat](https://github.com/mindu2kk/TruyenKieuChat/tree/5e08978520d733d868fece2752d0afcff91893a4) | 文学问答查询缓存按模型、任务类型、维数和文本键读取。 | 1,894 | 8,192 | 0 | 101.8 / 157.1 / 129.8 | [用例与记录](../projects/truyenkieu/runs/18dde8a1) |
| [muneeb12011/AgentFlow-OS](https://github.com/muneeb12011/AgentFlow-OS/tree/9316ebe4a503202fad371ca865d462719142def7) | 按租户和用户保存工作流节点发言，并校验会话归属。 | 1,278 | 4,096 | 0 | 195.1 / 73.7 / 113.1 | [用例与记录](../projects/agentflow/runs/a76404c4) |
| [NezzyGremory/Data-Overview-Research-Assistant](https://github.com/NezzyGremory/Data-Overview-Research-Assistant/tree/dbd9b10587d73c61426ba16cbbc9e2ffba213e6e) | 数据研究助手保存回答、模型标识和引用来源。 | 1,247 | 4,096 | 0 | 147.4 / 64.7 / 87.7 | [用例与记录](../projects/doraai/runs/6eabff24) |
| [ohnotnow/gepetto-discord-bot](https://github.com/ohnotnow/gepetto-discord-bot/tree/8a9781c38a287f14c0b5d99de4a2ffc021f11576) | Discord 助手按服务器与用户隔离长期简介。 | 1,716 | 8,192 | 0 | 101.3 / 156.2 / 116.3 | [用例与记录](../projects/gepetto/runs/e445c444) |
| [OpenBMB/UltraRAG](https://github.com/OpenBMB/UltraRAG/tree/5f48fff03c749c04b804cd2b0505836b03ca1a1d) | RAG 工作台按用户保存管线会话，验证标题和消息列表。 | 1,643 | 4,096 | 0 | 175.4 / 94.7 / 131.9 | [用例与记录](../projects/ultrarag/runs/2b905922) |
| [P-Bao/ami-multimodal-retrieval](https://github.com/P-Bao/ami-multimodal-retrieval/tree/d759d7ae69f17b7f0c37b57270b83c569ccf496b) | 多模态检索服务批量写入和查询嵌入，同时验证未命中键。 | 11,733 | 8,192 | 0 | 1281.3 / 707.9 / 925.2 | [用例与记录](../projects/amiretrieval/runs/2b59aace) |
| [Rajaykumar12/ringo](https://github.com/Rajaykumar12/ringo/tree/919041ae4150810833cf9ee79e394d2246d64f20) | 聊天客户端批量保存用户和助手消息，校验会话分隔及双方角色。 | 8,770 | 8,192 | 0 | 1201.4 / 482.6 / 709.0 | [用例与记录](../projects/ringo/runs/5db154f8) |
| [ricopinazo/comai](https://github.com/ricopinazo/comai/tree/f56238188ea7fd4a5e5c32b3bc8c32dc6ab68eae) | 终端助手持久化结构化消息，通过重新打开会话校验角色和正文。 | 857 | 2,048 | 0 | 51.2 / 53.9 / 57.5 | [用例与记录](../projects/comai/runs/533ce19e) |
| [ronitrai27/Complete_Agentic_system](https://github.com/ronitrai27/Complete_Agentic_system/tree/3abdb6c348f7cf1e60087a604a2eb13f0d85edfb) | 保留路由及问答正文，并通过会话历史接口重载。 | 1,135 | 4,096 | 0 | 187.2 / 61.4 / 89.3 | [用例与记录](../projects/completerag/runs/7f9a20dc) |
| [scut-zx/Firefly_LLM_Finetune](https://github.com/scut-zx/Firefly_LLM_Finetune/tree/c4612578d220f165256de094626009a5dcbb0a5c) | 微调工作台保存模型回复，以会话 ID 核对角色和正文。 | 1,130 | 4,096 | 0 | 135.0 / 66.1 / 83.4 | [用例与记录](../projects/firefly/runs/ec50586e) |
| [sepehrtaji-dev/Nova-agent](https://github.com/sepehrtaji-dev/Nova-agent/tree/a5c9be8b67874ebbb80f8c8f4e219b30cbc09d57) | 本地助手保存附带来源的消息，按会话读回。 | 1,520 | 4,096 | 0 | 179.5 / 68.6 / 103.1 | [用例与记录](../projects/nova/runs/0dd6d613) |
| [shantanu-deshmukh/chunktuner](https://github.com/shantanu-deshmukh/chunktuner/tree/2e93db709cdb7e099df3a5a2195c0fa35034654e) | 分块效果调参工具按模型缓存文本嵌入，逐维校验。 | 8,472 | 8,192 | 0 | 2037.3 / 480.4 / 786.8 | [用例与记录](../projects/chunktuner/runs/93304772) |
| [shisa-ai/MELT](https://github.com/shisa-ai/MELT/tree/47c819f417b0d81a57f781ec54d8a5cf84e0c833) | 模型评估工具按任务、模型、提示和解码配置保存评分响应。 | 2,747 | 8,192 | 0 | 209.7 / 158.4 / 198.2 | [用例与记录](../projects/melt/runs/7addf87a) |
| [synthetic-sciences/delphi](https://github.com/synthetic-sciences/delphi/tree/a577dbbdfed105aad1f4526fde4bff7d648e30d3) | 结构化模型结果的持久缓存，重连后核对嵌套数据。 | 2,844 | 4,096 | 0 | 496247.8 / 127.6 / 223.4 | [用例与记录](../projects/delphi/runs/eecec8bd) |
| [teftef6220/Local_LLM_bot](https://github.com/teftef6220/Local_LLM_bot/tree/902b04803dd0c99c939fcf431dc86e32beab2b01) | 语音机器人保存一次问答并按说话人核对模型、Whisper 标记和正文。 | 4,791 | 8,192 | 0 | 679.5 / 280.4 / 403.9 | [用例与记录](../projects/localllmbot/runs/ab2f900b) |
| [Ttungx/tanwei](https://github.com/Ttungx/tanwei/tree/689b47404d42fccb85f2120e2eca660c4c6dc04b) | 中心智能体按对话重组消息历史，核对两种角色的顺序。 | 611 | 1,024 | 0 | 194.9 / 27.5 / 46.8 | [用例与记录](../projects/tanwei/runs/84c5f69e) |
| [vedantbarbhaya/QueryX](https://github.com/vedantbarbhaya/QueryX/tree/ec139a7b591af411894e3877de832d05d219e514) | 用用户、会话和查询来源元数据核对已保存的分析对话。 | 8,200 | 8,192 | 0 | 2438.7 / 682.9 / 369.4 | [用例与记录](../projects/queryx/runs/e6b2ea4e) |
| [Yashbhadiyadra/rag-harness](https://github.com/Yashbhadiyadra/rag-harness/tree/12d0b823a55ec1001497fbcfdfa16e487ad8e705) | 检索评估工具在摄取阶段存取嵌入，核对完整维数和数据。 | 16,843 | 8,192 | 0 | 2853.3 / 926.7 / 1399.3 | [用例与记录](../projects/ragharness/runs/5bf7e723) |
| [yuanjua/chiken](https://github.com/yuanjua/chiken/tree/57397d86dc96bc5b015d439842fba85621ee2266) | Zotero 助手问答历史，按会话核对提问角色和正文。 | 1,869 | 8,192 | 0 | 135.6 / 138.7 / 129.4 | [用例与记录](../projects/chiken/runs/a4116f64) |
| [yujiangsheng/Multimodal_Agent](https://github.com/yujiangsheng/Multimodal_Agent/tree/3237703e00769013c6085fa513e746378f57a6aa) | 多模态助手用真实消息 ID 读回正文，并验证附件元数据。 | 509 | 1,024 | 0 | 161.5 / 22.0 / 39.1 | [用例与记录](../projects/multimodal/runs/aa12ef10) |
| [yyh2003-10/DocMind](https://github.com/yyh2003-10/DocMind/tree/8d810cd3a187aace4368b517345bdd6dd2fa6064) | 文档 RAG 助手完整问答轮、引用和检索轨迹。 | 1,127 | 4,096 | 0 | 150.8 / 68.3 / 100.7 | [用例与记录](../projects/docmind/runs/b31bb04f) |
| [zebadiee/gh-ai-assistant](https://github.com/zebadiee/gh-ai-assistant/tree/ac77dfd7e75ebf00f4a58cb4f3a816d8f8326f7b) | GitHub 助手对话持久化，核对消息角色、模型和用量。 | 884 | 2,048 | 0 | 206.2 / 50.4 / 80.2 | [用例与记录](../projects/ghassistant/runs/ec59c7db) |
| [zitouthani/RSLM](https://github.com/zitouthani/RSLM/tree/89e8dc403b23d580ef9c9f0bdc37cc43579c5a77) | 多轮文档助手将完整对话序列化后保存和重载。 | 1,402 | 4,096 | 0 | 130.9 / 95.2 / 111.4 | [用例与记录](../projects/rslm/runs/cacafabb) |

## 在当前测试机复跑

以下命令会读取已核验的源码快照，使用同一个已固定版本的本机 MatrixOne，并在独立数据库和输出目录重跑。将 `ag3nt` 换成项目证据路径中的目录名即可。

```bash
cd /workspace/mo-ai-200
/workspace/mo-ai-dec/current-batch/toolkit-venv/bin/python bench/replay_snapshot.py ag3nt
```

归档中的 `SHA256.json` 可用于逐文件校验。工作区保留了数据库实例、Python 环境以及源构建目录。


[项目与源码 CSV](projects.csv) · [按档位下载 CSV](load-levels.csv) · [证据核验 JSON](audited.json) · [构建身份](live-build.json) · [环境与依赖](runtime-inventory.json) · [仓库去重依据](prior-150.json)
