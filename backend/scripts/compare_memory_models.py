"""Small, reproducible retrieval probe. No model downloads and no real user messages."""

import argparse
from pathlib import Path
from statistics import median
from time import perf_counter

# One deliberately short source per query, including several hard negatives.
PAIRS = [
    ("青岚项目的正式发布日期定为六月十二日。", "青岚什么时候上线？"),
    ("青岚的人力成本上限为三十万元。", "青岚人员预算有多少？"),
    ("青岚项目的对外联络由何雨负责。", "青岚的客户找谁对接？"),
    ("海棠项目的产品负责人是韩真。", "海棠的产品归谁管？"),
    ("海棠项目计划十月完成首批交付。", "海棠最早几月能收到货？"),
    ("海棠项目采用蓝绿部署，紧急时切回上一环境。", "海棠发布出故障怎么回滚？"),
    ("门店试点首批覆盖十二家，均在深圳。", "试营业在什么城市进行？"),
    ("首轮内测仅邀请受访的二十位设计师。", "谁能体验早期测试版？"),
    ("后端选用 PostgreSQL，并开启向量扩展。", "我们用的数据库是什么？"),
    ("电脑上的日常资料每晚增量备份，周日做全量。", "个人文件多久留一个副本？"),
    ("差旅住宿报销标准最高每晚六百元。", "出差住酒店能花多少钱？"),
    ("会议室预订须提前半天向前台登记。", "要在哪里预约开会的地方？"),
    ("设计团队日常协作使用飞书。", "设计师平常用什么软件沟通？"),
    ("我习惯喝燕麦奶拿铁，不另外加糖。", "帮我点咖啡时有什么偏好？"),
    ("我家的橘猫叫团子，喜欢晒太阳。", "我的宠物叫什么名字？"),
    ("我习惯先看三行结论，再看详细推导。", "回答的排版顺序我喜欢怎样的？"),
    ("我们每周三傍晚六点固定开远程例会。", "线上周会是哪天几点？"),
    ("秋季出游的集合地点改到了火车站东广场。", "这次旅行在哪儿碰头？"),
    ("松林航空的订票确认号为 Pine-372。", "Pine-372 对应哪家航空公司？"),
    ("松林航空的行李额度为二十三公斤。", "坐松林的飞机能托运多重？"),
    ("工单 TK-7819 的异常来自驱动版本。", "TK-7819"),
    ("工单 TK-7810 的处理人是周行。", "TK-7810 该找谁？"),
    ("We chose SQLite for the portable edition.", "Which database runs in the portable build?"),
    ("The quarterly review happens on the last Friday of March.", "When is our quarterly review?"),
]
MISSES = ["冰岛的首都是哪里？", "银河系有多少颗恒星？", "怎样修剪月季？", "什么是光合作用？"]


def measure_lexical():
    from app.services.rag import RagService

    hits = 0
    for document, query in PAIRS:
        if any(term in document.casefold() for term in RagService._keyword_terms(query)):
            hits += 1
    print(f"Expected source contains at least one lexical query term: {hits}/{len(PAIRS)}")


def measure(path: Path, *, verbose=False):
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    tok = Tokenizer.from_file(str(path / "tokenizer.json"))
    tok.enable_truncation(128)
    tok.enable_padding(pad_id=tok.padding["pad_id"] if tok.padding else 0)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    opts.inter_op_num_threads = 1
    engine = ort.InferenceSession(str(path / "model.onnx"), opts, providers=["CPUExecutionProvider"])
    inputs = {i.name for i in engine.get_inputs()}

    def encode(texts):
        seq = tok.encode_batch(texts)
        feed = {
            "input_ids": np.asarray([s.ids for s in seq], dtype=np.int64),
            "attention_mask": np.asarray([s.attention_mask for s in seq], dtype=np.int64),
            "token_type_ids": np.asarray([s.type_ids for s in seq], dtype=np.int64),
        }
        hidden = engine.run(None, {k: v for k, v in feed.items() if k in inputs})[0]
        mask = feed["attention_mask"][:, :, None]
        pooled = hidden[:, 0] if hidden.shape[-1] == 512 else (hidden * mask).sum(1) / mask.sum(1)
        return pooled / np.linalg.norm(pooled, axis=1, keepdims=True)

    documents = np.concatenate([encode([d for d, _ in PAIRS[i:i + 4]]) for i in range(0, len(PAIRS), 4)])
    times, ranks = [], []
    for i, query in enumerate([q for _, q in PAIRS] + MISSES):
        start = perf_counter()
        scores = documents @ encode([query])[0]
        times.append((perf_counter() - start) * 1000)
        order = np.argsort(-scores)
        if i < len(PAIRS):
            rank = list(order).index(i) + 1
            ranks.append(rank)
            if verbose:
                print(f"{i + 1:2}: #{rank} expected {scores[i]:.3f} best {scores[order[0]]:.3f} "
                      f"#{order[0] + 1} gap {scores[order[0]] - scores[order[1]]:.3f}")
        else:
            print(f"No match probe {i - len(PAIRS) + 1}: max {scores.max():.3f}")
    print(f"{path.name}: R@1 {ranks.count(1)}/{len(ranks)}, R@3 {sum(r <= 3 for r in ranks)}/{len(ranks)}, "
          f"MRR {sum(1 / r for r in ranks) / len(ranks):.3f}, median query {median(times):.1f} ms")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", nargs="+", type=Path)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    measure_lexical()
    for directory in args.models:
        measure(directory, verbose=args.verbose)
