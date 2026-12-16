# 自动记忆与本机检索

## 目标和基线

2026-12-16 从 Windows 1.1.0 的 `0eb0d13` 开始，在 `test` 工作树的 `codex/memory-lifecycle` 分支实现。交付目标是让用户今天告诉工作区一个决定，换个说法、重启或换个模型后还能追溯；决定变更后能区分现状与历史。保持双击启动、同一 Windows 用户免登录、客户端与本机网页共用数据，不加入商业功能。

旧版已经有资料空间、关键词索引、外部向量与重排选项、单对话摘要、显式摘录和整轮保存。默认情况下，聊天记录中的决定不会在新对话中被主动找回。空间的自动归类主要匹配关键词。参考 [MemoryBox 对话范围](https://docs.memorybox.ai/phases/active-chats) 和[空间](https://docs.memorybox.ai/phases/my-spaces)，以可观察的产品效果做比较。厂商私有算法、训练数据和参数未知。

## 方案依据

| 问题 | 参考 | 在本项目里验证的做法 |
| --- | --- | --- |
| 记什么 | [Mem0 论文](https://arxiv.org/abs/2504.19413)与[开源项目](https://github.com/mem0ai/mem0) | 把长期有效的事实从原始对话中分离，保留证据，不将整段聊天默认塞进索引。个人电脑优先本地处理，避免为了记忆另发一次远程模型请求 |
| 变更后如何回答 | [Zep 论文](https://arxiv.org/abs/2501.13956)与[Graphiti](https://github.com/getzep/graphiti) | 记住来源和有效时间。针对同一项目里的同一事实更新，历史可回看，普通召回只取当前值。沿用 PostgreSQL 事务与 pgvector |
| 能否换个说法 | [BGE 中文向量模型](https://huggingface.co/BAAI/bge-small-zh-v1.5)与[多语言 MiniLM](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2) | 对比 CPU 上的量化模型与纯文本检索。保留专有名词、数字和编号的精确匹配，语义候选必须经过相同的用户与空间过滤 |
| 怎样验收 | [LongMemEval 论文](https://arxiv.org/abs/2410.10813)和[评测代码](https://github.com/xiaowu0162/LongMemEval) | 使用合成的中文场景单独检查抽取、多轮引用、时间、更新和拒答。测量进模型的证据与最终显示。自建场景的结果仅代表本地测试，不等同于公开榜单成绩 |

## 验收用例

1. 在项目 A 说出负责人、交付时间或预算，另开对话改用不同说法提问。能命中正确记录、定位来源。
2. 在 B 里设置相似的项目字段，单选 A 时 B 的证据不能进入模型。明确限定资料、仅本对话、无记忆和其他账号分别检查。
3. 再次确认不会重复保存。宣布变更后新日期优先，能查看旧值、手动修正和忘记。删除来源后不再召回。
4. 问句、假设、模型猜测、敏感口令和工具返回不会自行成为长期事实。历史资料只在用户主动选择时整理。
5. 没有对话模型时，可以仅靠本机摘录找回记忆和原文。切断网络、关掉外部向量服务和更换模型不应破坏已存证据。
6. 测试升级、重启、客户端与浏览器交接、工具确认、窄屏、旧数据与备份恢复。保留已有 SSE 事件和工具审计边界。

## 01 · 在目标电脑上选模型

在 Windows x64 上以 ONNX Runtime CPU、两条计算线程、批量编码 24 条短文，逐条查询。样本见 [compare_memory_models.py](../../backend/scripts/compare_memory_models.py)，包含 24 个正确来源和 4 个无关问题。对照同一组原文，原来的关键词提取有 13 问能在正确原文中找到至少一个词。这个数字只衡量词面覆盖。下表衡量单独使用向量时的排名，耗时包含分词和余弦排序，不含首次加载、数据库、对话模型和界面耗时。

| 量化权重和固定版本 | ONNX 文件大小 | 第一名 | 前三名 | 平均倒数排名 | 热查询中位数 |
| --- | ---: | ---: | ---: | ---: | ---: |
| [BGE small 中文 v1.5](https://huggingface.co/Xenova/bge-small-zh-v1.5/tree/75c43b069aac4d136ba6bc1122f995fedcfd2781) | 24.0 MB | 24/24 | 24/24 | 1.000 | 1.3 ms |
| [multilingual MiniLM L12 v2](https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2/tree/2c4055b12046f11709e9df2c122e59ffbdc2f900) | 118.3 MB | 18/24 | 23/24 | 0.849 | 2.9 ms |

选择 BGE 的 512 维 CLS 向量。4 问无关问题最高相似度为 0.318、0.356、0.380、0.398，最弱的正确结果为 0.397。分数有交叠，所以召回还需检查范围、实体和证据强度。短句排名不能代表整套记忆的准确率。保留关键词通道和原有远端索引。

桌面构建阶段校验模型和分词器的 SHA-256，附带[许可说明](../../desktop/model-NOTICE.txt)。推理发生在本机，长片段切成重叠窗口并合并，各窗口只取首向量。文件缺失、损坏或运行库不可用时降级。模型和第三方运行库不进 Git。

源码环境在 `backend` 内执行 `uv sync --locked --extra dev --extra local-memory`。在仓库根目录执行 `python desktop/prepare_runtime.py --model-only --cache .local/windows-model` 准备 BGE。对比时将两个固定版本的 `tokenizer.json` 和 `onnx/model_quantized.onnx` 分别放入独立目录，每个权重文件改名为 `model.onnx`。在激活后端环境后执行 `python -m scripts.compare_memory_models <BGE目录> <MiniLM目录> --verbose`。

## 02 · 分开存储与升级

`0015_workspace_memory` 增加 `knowledge_chunks.local_embedding`、账号级 `workspace_preferences.memory_enabled` 和 `memory_facts`。当前值由两个部分唯一索引约束，分别覆盖已分配和未分配空间。外键使删除原消息、账号、所属空间时同步删除派生事实。旧资料的原文、块编号、远端向量和消息保持不变，升级不会扫描历史对话。

独立版只对自身管理的私有本机库从 `0014_episode_ranges` 做一次事务升级。已有版本直接启动，来源未知的结构停止启动并报告，不建新库覆盖已有资料。源码和关联工作区由维护者备份后执行 `alembic upgrade head`。结构降级会删除新增的事实与本机向量，只能在可丢弃的副本演练。

在隔离的 PostgreSQL 中执行升级、`alembic check`、回退一版、再升级。启动、就绪和工作区运行测试合计 51 项通过。

## 03 · 把向量接到实际资料库

沿用 pgvector 和[倒数排名融合](https://cormack.uwaterloo.ca/cormack/cormacksigir09-rrf.pdf)。先用 SQL 限定账号、对话、资料、空间和版本，再合并本机、关键词和用户开启的外部通道。相同分数共享名次。现有多样性选择继续减少连续重复片段。对类似 `TK-7810` 的编号要求完整命中。

第一轮实际入库中，24 道题有 18 道首位正确。复查发现短笔记的任意标题扰动句向量，多个重叠汉字片段会把同一个项目名重复计分，英文单词和“比较一下”一类短请求也可能误中。单块改用正文，多块仍加入标题层级。融合常数保留 60，本机语义权重取 1.25。中文长句阈值 0.47，候选足够且首位优势至少 0.035 时放宽到 0.42，短句和非中文使用更严格的阈值。这些是本地试验参数。

用[真实 PostgreSQL 集成用例](../../backend/tests/workspace/test_local_retrieval.py)复测。关键词排序首位正确 7/24、前三名 13/24，本机混合检索首位正确 22/24。另两题“我们用的数据库是什么”和“这次旅行在哪儿碰头”未返回正确来源。4 个无关问题均未返回资料。4 道另写的中文问题均首位正确。样本小且用于调参，不能据此推断其他语料上的命中率。真实模型下检索及工作区回归 106 项通过。
