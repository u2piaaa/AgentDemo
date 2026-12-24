# 公开 RAG 评测的复现与核验记录

[返回实测结果](rag-2026.md) · [检索入口](../../backend/tests/workspace/test_rag_benchmarks.py) · [数据适配器](../../backend/tests/workspace/rag2026/) · [聊天接口](../../backend/tests/workspace/test_rgb_chat.py) · [长期记忆](../../backend/tests/workspace/test_longmemeval.py)

## 目的与边界

旧测试只覆盖中文单一出处命中。2026-12-24 的目标是用新发布的基准和经典对照，追踪从候选、融合、重排、过滤到回答和历史证据的损失。被测基线为 `ddba1e900229073f2afa737c59843ad24ce9727c`，保留 CMRC 入口并共用同一次检索的排名记录器。此次新增内容仅用于测试，关闭评测环境变量时默认跳过需要数据的用例。版本库不保存语料、模型或运行输出。

- 机器使用 Windows、Python 3.12.8、pytest 9.2.0、PostgreSQL 16.14、pgvector 0.8.1、ONNX Runtime 1.32.0、tokenizers 0.23.3、PyArrow 27.0.0。BGE-small-zh-v1.5 Q8 由产品校验并在 CPU 执行。使用独立集群、随机测试用户、空记忆库和本地检索。去掉文件路径和标注，按来源键的 SHA-256 排序后以序号为标题。题内池逐题回滚，共享池一次导入。
- 真实模型使用 RTX 5070 Ti、llama.cpp build 13548、Qwen3-8B Q8_0，GGUF SHA-256 为 `408b955510e196121c1c375201744783b5c9a43c7956d73fc78df54c66e883d6`。温度 0、关闭思考、上下文 6,144 tokens、单槽、seed 42、模型别名 `qwen3-8b`。一般回答限制 96 tokens，CRUD 384，裁判 800。较长的生成可能截断。
- 下载仅涉及 GitHub、Hugging Face 及镜像的公开文件和 Python 包。使用原站元数据、分段摘要或 Git 对象核验版本。没有调用付费模型、在线嵌入、外部重排、外部裁判或联网工具。生成和裁判只向显式指定的回环模型端口发送公开测试文本。临时用户与真实账号分开。
- 首轮三个并行的大批量导入在同一个空库内查询很慢，主动取消查询并核对回滚后，每个并行任务使用独立的已迁移测试库。大于 100 篇的候选池在导入后执行 ANALYZE 更新查询计划统计。未改检索 SQL。多组同时运行，耗时包含竞争，只用于定位问题。第二轮各项检索中位数约 27–254 毫秒，P95 约 43–400 毫秒。
- 14 组检索独立导入两次，包括 StratRAG 的两种候选设置，逐题比对关键词、本地向量、混合及过滤后前四条的来源 ID，顺序一致。LongMemEval 独立导入两次的捕获计数和返回会话顺序一致。模型生成没有做跨硬件一致性验证。对照检查运行了本地检索、自动记忆、工作区、AgentRuntime 及评测单元测试，112 通过、21 个按条件跳过。带数据和模型的任务另外执行。

## 数据与选择

只需准备计划运行的任务。下列路径相对于环境变量 `AGENTDEMO_RAG_BENCH`。各适配器固定文件摘要或选中记录的摘要。请遵循原数据许可和署名要求。部分数据重用更早的原文，年份指评测版本。缩小候选库、预留正例、固定题内池都会改变难度，结果不能与公开榜单直接比较。

### 2026 年版本

- [AgenticRetrievalBench](https://huggingface.co/datasets/PrismShadow/AgenticRetrievalBench/tree/1bdcd3403fcaa270a544d516e73769268dd9b3f0) 在 [2026 年 1 月上传数据](https://huggingface.co/datasets/PrismShadow/AgenticRetrievalBench/commits/main)，法律部分源自 LexRAG。将 rawData 下的 law_current_question_query.tsv、law_prefix_question_query.tsv、law_subset.tsv 和 qrelData 下的 law_dev.tsv 平放于 `zh/`。识别跨行法条。在 4,733 道有标签的问题中按问题 ID 哈希取前 500，保留对应正例，按原文 ID 哈希从 17,229 篇中补足 2,500 篇。仅取用户问题，未加入历史答案。
- [MTRAG-UN](https://github.com/IBM/mt-rag-benchmark/tree/e0970de1b1207c2a9506adf238e6e1a22037e38a/mtragun-human) 用于 [SemEval 2026 Task 8](https://aclanthology.org/2026.semeval-1.447/)。将 generation_tasks/reference.jsonl 和 retrieval_tasks/qrels 下的 cloud.tsv、govt.tsv、fiqa.tsv、clapnq.tsv 平放到 `mtrag/`。使用四域原文并池，1,152 个片段 ID 合并成 1,140 段，标注同步归并。507 题中 285 题可答，47 题部分可答，97 题不可答，另 78 题意图不明确不计分。使用参考上下文汇总池，未使用未公开的 Banking 和 Telco。独立生成对照取全部不可答和任务 ID 哈希最小的 97 道完全可答题。
- [EnterpriseRAG-Bench v1.0.0](https://github.com/onyx-dot-app/EnterpriseRAG-Bench/releases/tag/v1.0.0) 取 questions.jsonl 和 Jira、Confluence 各两个 ZIP，按 [文件清单](../../backend/tests/workspace/rag2026/enterprise.py) 放入 `enterprise/source/`。两域全体 130 道有标签问题，212 篇标注材料和按路径哈希抽取的 44 篇干扰。qst_0413 同一 ID 实际对应两篇不同正文，按路径分别计数。12 题需要超过三篇材料。
- [StratRAG 验证集](https://huggingface.co/datasets/Aryanp088/StratRAG/tree/9168476d302ec6e1d4368ce3f22b075b7fcbcc8c/data) 使用 `strat/validation-00000-of-00001.parquet`。同仓库旧 val.jsonl 有 139 题标注为空，且题目不同，不参与评分。Parquet 200 题各有两篇标注。去掉占位后 199 题各 10 篇，1 题 7 篇。按内容哈希标识并重新排序，避免原文件把标注文档放在前面的偏差。第二种设置合并去重为 1,994 篇。

### 用户指定的经典对照

- C-MTEB 取下表三个任务的 queries、corpus 和对应 qrels 的 dev Parquet 文件，保留文件名平放于 `chinese/`，详见[文件摘要](../../backend/tests/workspace/rag2026/chinese.py)。按问题 ID 哈希各取前 150 题，保留所有得分大于零的文档，再按段落 ID 哈希各补到 1,200 篇。这里只评检索子任务和 Demo 的本地排序。

| 任务 | 语料与问题 | 相关性标注 | 原始候选数 |
| --- | --- | --- | ---: |
| 电商 | [EcomRetrieval](https://huggingface.co/datasets/C-MTEB/EcomRetrieval/tree/687de13dc7294d6fd9be10c6945f9e8fec8166b9/data) | [dev](https://huggingface.co/datasets/C-MTEB/EcomRetrieval-qrels/tree/39c90699b034ec22ac45b3abf5b0bbb5ffd421f9/data) | 100,902 |
| T2Ranking | [T2Retrieval](https://huggingface.co/datasets/C-MTEB/T2Retrieval/tree/8731a845f1bf500a4f111cf1070785c793d10e64/data) | [dev](https://huggingface.co/datasets/C-MTEB/T2Retrieval-qrels/tree/1c83b8d1544e529875e3f6930f3a1fcf749a8e97/data) | 118,605 |
| DuReader | [DuRetrieval](https://huggingface.co/datasets/C-MTEB/DuRetrieval/tree/a1a333e290fe30b10f3f56498e3a0d911a693ced/data) | [dev](https://huggingface.co/datasets/C-MTEB/DuRetrieval-qrels/tree/497b7bd1bbb25cb3757ff34d95a8be50a3de2279/data) | 100,001 |

- [CRUD-RAG](https://github.com/IAAR-Shanghai/CRUD_RAG/tree/1aace383994e1f68efa12cf2a8e2dadfb4102ceb/data/crud_split) 原文件放 `cnrag/crud/data/crud_split/split_merged.json`。按类型和 ID 哈希排序，每事件限一次。用相关报道、新闻剩余部分或原问题对应报道构成候选，续写排除原文，排除参考答案全文泄漏及重复项，再补到 300 篇。来源按同事件对应关系构造，不能当作官方检索标注。
- [RGB](https://github.com/chen700564/RGB/tree/65ec39e40e7dc9abb50e9bf1b4f32be3f6f16615/data) 将 zh_refine.json、zh_int.json、zh_fact.json 放 `cnrag/rgb/data/`。按 ID 哈希抽取能组成指定候选池的问题，先检验正例含参考词、负例不含参考词。反事实给一真、一伪、两条干扰。60 个问题构成 100 个场景，输入发生变化的三组不能当作独立问题。
- [RAGBench](https://huggingface.co/datasets/rungalileo/ragbench/tree/97808f3e5fd16ede40bbff6c2949af8139b2eb7b/delucionqa) 将 test 分片重命名为 `ragbench/delucionqa.parquet`。184 行合并为 92 题，235 段原文入共享池。采用 Ragas 0.4.4 的 IDBasedContextPrecision、IDBasedContextRecall、Faithfulness 和 AnswerRelevancy，后者设 strictness=1。无实质回答的题不评断言支持度。
- 下面四项文件平放在 `multihop/source/`。多跳保留材料自身的标题。HotpotQA 和 StratRAG 共享部分原始数据，不能视为完全独立的证据。

| 任务 | 输入和筛选 |
| --- | --- |
| [HotpotQA](https://huggingface.co/datasets/hotpotqa/hotpot_qa/tree/1908d6afbbead072334abe2965f91bd2709910ab) | [distractor 验证集前 100 行](https://datasets-server.huggingface.co/rows?dataset=hotpotqa%2Fhotpot_qa&config=distractor&split=validation&offset=0&length=100) 保存为 hotpot.json。去掉只有两篇正例的一题，保留 99 题和各自 10 篇候选。 |
| [MuSiQue](https://huggingface.co/datasets/dgslibisey/MuSiQue/tree/c8f4f8c9465fb69d31a8eae894c3fd509c4ca321) | musique_ans_v1.0_dev.jsonl。读取 [三个固定字节区间](../../backend/tests/workspace/rag2026/distractor.py)，去掉边界行，按 ID 哈希取 2、3、4 跳各 30 题，每题 20 段。 |
| [MultiHop-RAG](https://huggingface.co/datasets/yixuantt/MultiHopRAG/tree/71ac0d0bd1f951d2d6b70311f7d2ae404e1ffa82) | MultiHopRAG.json、corpus.json。按问题哈希选推断、比较、时间各 30 题和无答案 10 题。用 134 篇证据与 26 篇按 URL 哈希排列的干扰。 |
| [LongMemEval-S](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/tree/98d7416c24c778c2fee6e6f3006e7a073259d48f) | longmemeval_s_cleaned.json。按[固定的 30 个问题 ID](../../backend/tests/workspace/rag2026/longmem.py)核验原始记录。保留目标会话及每题四个按哈希选取的干扰会话。对拒答题保留相似会话作干扰。自动事实按用户原话提取，保存问答按对话轮索引。 |

## 执行与核对

在独立环境安装 backend 的 dev 和 local-memory 依赖，按需增加 PyArrow。Ragas 单独安装到额外目录并仅在运行裁判时加入模块路径。先准备全新的 PostgreSQL 16 + pgvector 库并运行 `alembic upgrade head`。下面是从项目根目录执行的 PowerShell 示例。将端口、测试库、语料和已校验的本地模型路径替换为本机测试值。所有输入均从本机读取。保留新建的空输出目录，避免覆盖以前的结果。

```powershell
$cache = python -B desktop/cache_paths.py
$env:TMP = $env:TEMP = $cache
$env:TEST_DATABASE_URL = $env:DATABASE_URL = 'postgresql+asyncpg://raglab@127.0.0.1:58642/bench26'
$env:AGENTDEMO_LOCAL_MODEL_DIR = 'D:\models\bge'
$env:AGENTDEMO_RAG_BENCH = Join-Path $cache 'rag26'
$env:AGENTDEMO_RAG_RESULTS = Join-Path $cache ('evaluation-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $env:AGENTDEMO_RAG_RESULTS -Force
$env:AGENTDEMO_RAG_REPLAY = '1'
Set-Location backend
$env:PYTHONPATH = (Resolve-Path tests/workspace).Path
python -B -m alembic upgrade head
python -B -m pytest -o "cache_dir=$cache\pytest" -qs tests/workspace/test_rag_benchmarks.py tests/workspace/test_longmemeval.py
```

单项可在检索命令末尾追加 `-k "strat_shared"` 等参数。生成可另行运行，先将本地模型端点绑定到 127.0.0.1，在同一终端继续。检索重放分开向检索器传问题、向生成器传答题格式要求。聊天测试将两者作为同一用户消息，用真实 ASGI 路由、LangGraph、模型和数据库，认证由 fixture 提供，不执行工具。

```powershell
$env:AGENTDEMO_RAG_PORT = '58643'
python -B -m rag2026.answers strat_shared:none strat_shared:rag strat_shared:gold hotpotqa:rag musique:rag multihoprag:rag mtrag:rag ragbench:rag
python -B -m rag2026.cn_answers crud rgb
python -B -m rag2026.memory_answers
python -B -m pytest -o "cache_dir=$cache\pytest" -qs tests/workspace/test_rgb_chat.py
$env:PYTHONPATH = "D:\test-deps\ragas;$env:PYTHONPATH"
python -B -m rag2026.ragas_local
```

结果包含来源 ID、排名和时间。启用重放会保存原文片段和回答，只存放于本地，不能提交、分发或写进个人资料库。通过 pytest 说明测试条件和记录完整。模型回答质量另见[结果表](rag-2026.md)。
