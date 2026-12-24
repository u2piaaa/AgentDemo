"""Load text and judgements separately. Only the caller indexes raw documents."""

from pathlib import Path

from .chinese import FILES, chinese_pool
from .crud import crud
from .datasets import law_pool, ragbench_pool, strat_pools
from .distractor import hotpot, musique
from .enterprise import enterprise
from .mtrag import prepare
from .multi import multihoprag
from .rgb import rgb


def dataset(name: str, root: Path):
    if name in FILES:
        return chinese_pool(root / "chinese", name)
    if name == "zh":
        return law_pool(root / name)
    if name == "ragbench":
        return ragbench_pool(root / name)
    if name == "strat_shared":
        return next(strat_pools(root / "strat", shared=True))
    load, folder = {
        "enterprise": (enterprise, "enterprise/source"),
        "mtrag": (prepare, "mtrag"),
        "crud": (crud, "cnrag/crud"),
        "rgb": (rgb, "cnrag/rgb"),
        "hotpotqa": (hotpot, "multihop/source"),
        "musique": (musique, "multihop/source"),
        "multihoprag": (multihoprag, "multihop/source"),
    }[name]
    bundle = load(root / folder)
    return bundle["docs"], bundle["queries"]


def pools(name, root):
    if name == "strat_local":
        yield from strat_pools(root / "strat", shared=False)
        return
    docs, tasks = dataset(name, root)
    if "pool" in tasks[0]:
        for task in tasks:
            yield {key: docs[key] for key in task["pool"]}, [task]
    else:
        yield docs, tasks
