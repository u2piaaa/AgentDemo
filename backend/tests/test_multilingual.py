"""No models or network required, including in CI."""

import time
from pathlib import Path

import pytest

from app.services import multilingual as local


def test_asset_integrity_and_missing_model(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTDEMO_MULTILINGUAL_DIR", str(tmp_path))
    assert local.directory() == tmp_path and not local.available()
    for name in local.ASSETS:
        (tmp_path / name).write_bytes(b"invalid")
    assert local.available()
    with pytest.raises(ValueError, match="digest"):
        local.Encoder(tmp_path)
    assert local.run("test", ["selection"], time.monotonic() + 1) == []
    assert local.run("test", ["selection"], time.monotonic() - 1) == []
    monkeypatch.delenv("AGENTDEMO_MULTILINGUAL_DIR")
    assert local.directory().name == local.MODEL_ID


def test_windows_preserve_paragraph_order_and_remove_attribution_for_ranking():
    first = "A quiet mountain. " * 25
    slices = list(
        local.windows("# title\n" + first + "A sunny meadow.\n© Contributing authors\nCC BY-SA")
    )
    assert len(slices) == 2
    assert " ".join(slices).endswith("A sunny meadow.")
    assert "title" not in str(slices) and "CC BY" not in str(slices)
    assert local.script("100") == ""
    assert local.script("室内照明。") == "han"
    assert local.script("Trains and bicycles.") == "latin"


async def test_multilingual_selection_ranks_independently_without_overriding_chinese(monkeypatch):
    monkeypatch.setattr(local, "available", lambda: True)

    def encode(query, passages, deadline):
        assert query == "在哪里换乘夜班车？" and time.monotonic() < deadline
        assert passages == ["Autumn leaves", "Night buses stop here", "Rates", "Rentals"]
        return [0.71, 0.9, 0.85, 0.85]

    monkeypatch.setattr(local, "run", encode)
    groups = {
        "journey": ["Autumn leaves", "Night buses stop here"],
        "prices": ["Rates", "Rentals"],
        "leaflet": ["本地巴士时刻", "车站营业时间"],
        "short": ["Only one note."],
    }
    result = await local.best("在哪里换乘夜班车？", groups)
    assert set(result) == {"journey"} and result["journey"][0] == 1
    assert result["journey"][1] == pytest.approx(0.9)
    assert await local.best("ok", groups) == {}
    assert await local.best("where is it?", {**groups, "extra": ["x"]}) == {}
    assert await local.best("Transportation", {"a": groups["journey"]}) == {}


async def test_bounded_local_fallback_does_not_use_a_partial_document(monkeypatch):
    monkeypatch.setattr(local, "available", lambda: True)
    assert not await local.rank("Where does it go?", ["one"] * (local.MAX_CHUNKS + 1))
    assert not await local.rank("What happens here?", ["# skipped", "CC BY-SA"])

    def timeout(*args):
        raise TimeoutError

    monkeypatch.setattr(local, "run", timeout)
    assert not await local.rank("where is the station?", ["one", "two"])
    monkeypatch.setattr(local, "run", lambda *args: [0.9])
    assert not await local.rank("where is the station?", ["one", "two"])
    monkeypatch.setattr(local, "run", lambda *args: [0.1, 0.6])
    assert not await local.best("Where is the station?", {"a": ["one", "two"]})


def test_model_subdirectory_can_be_supplied_for_local_checkout(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("AGENTDEMO_MULTILINGUAL_DIR", raising=False)
    monkeypatch.setattr(local, "ROOT", tmp_path)
    assert local.directory() == tmp_path / ".local" / "memory-models" / local.MODEL_ID
    assets = tmp_path / "runtime" / "models" / local.MODEL_ID
    assets.mkdir(parents=True)
    assert local.directory() == assets


@pytest.mark.parametrize(
    "scores, expected", [([0.90, 0.66, 0.88, 0.86], 1), ([0.90, 0.82, 0.88, 0.86], 0)]
)
async def test_window_support_resolves_weak_peaks_but_preserves_strong_matches(
    monkeypatch, scores, expected
):
    monkeypatch.setattr(local, "available", lambda: True)
    lead = "A meeting to discuss the evening service was arranged. " * 7
    noise = "The canteen subsequently placed an order for extra chairs. " * 6
    action = "The duty manager assigned a replacement for the evening run. " * 6
    detail = "The replacement service stops by the back entrance after six. " * 5
    sections = [lead + noise, action + detail, "The office sells postcards."]
    calls = []

    def encode(query, passages, deadline):
        calls.append(passages)
        return [*scores, 0.65]

    monkeypatch.setattr(local, "run", encode)
    found = await local.best("晚班的替代服务停靠哪里？", {"record": sections})
    assert calls == [[lead.strip(), noise.strip(), action.strip(), detail.strip(), sections[2]]]
    assert found["record"][0] == expected


async def test_repeated_tail_prefers_complete_context_only_in_that_document(monkeypatch):
    monkeypatch.setattr(local, "available", lambda: True)
    shared = "The archive entry has the revised address. ".ljust(120)
    tail = shared + "\nCC BY-SA"
    preceding = "The new terminal is near the gym. " + shared
    sections = {
        "overlap": [preceding, tail],
        "independent": ["Separate offices.", tail],
    }
    monkeypatch.setattr(local, "run", lambda *args: [0.79, 0.91, 0.7, 0.91])
    result = await local.best("Where is the revised address?", sections)
    assert result["overlap"] == (0, pytest.approx(0.91))
    assert result["independent"] == (1, pytest.approx(0.91))


async def test_removes_only_the_clipped_repeat_and_keeps_new_tail_evidence(monkeypatch):
    monkeypatch.setattr(local, "available", lambda: True)
    shared = "iver completed the first delivery. ".ljust(120)
    first = "The designated dr" + shared
    remainder = "The next delivery was cancelled because of snow."
    last = shared + remainder
    calls = []

    def encode(query, passages, deadline):
        calls.append(passages)
        return [0.68, 0.9]

    monkeypatch.setattr(local, "run", encode)
    sections = {"round": [first, last]}
    result = await local.best("为什么取消第二次配送？", sections)
    assert result["round"][0] == 1
    assert calls == [[first.strip(), remainder]]
    assert sections["round"] == [first, last]
