from pathlib import Path

import pytest

from app.services import workspace_files as files


@pytest.mark.parametrize("part", [
    ".ENV.local", "mcp.servers.json", ".git/config", ".local/logs/notes.txt",
    "node_modules/tool/package.json", "private.KEY", "models.dat", "runtime/python/note.txt",
])
def test_private_files_omitted_from_all_three_tools(tmp_path, part):
    target = tmp_path / part
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("PRIVATE_HINT", encoding="utf-8")
    with pytest.raises(ValueError, match="protected"):
        files.read(tmp_path, part)
    assert files.search(tmp_path, "PRIVATE_HINT", ".")["results"] == []
    assert not files.listing(tmp_path, ".")["entries"]


def test_offsets_and_relative_names_keep_reads_bounded(tmp_path):
    contents = "开场" + "abc" * 2500 + "最后一行"
    (tmp_path / "故事.txt").write_text(contents, encoding="utf-8")
    first = files.read(tmp_path, "故事.txt")
    end = files.read(tmp_path, "故事.txt", start=first["next_start"])
    assert end["next_start"] is None
    assert first["content"] + end["content"] == contents
    assert str(tmp_path) not in str(first)
    match = files.search(tmp_path, "最后一行", ".")["results"][0]
    assert match["path"] == "故事.txt"
    assert match["line"] == 1 and "最后一行" in match["text"]


def test_search_reports_skipped_files_and_result_limit(tmp_path, monkeypatch):
    for name in ("x", "b", "a"):
        (tmp_path / f"{name}.md").write_text("test", encoding="utf-8")
    (tmp_path / "bad.txt").write_bytes(b"\x00\x01")
    monkeypatch.setattr(files, "MAX_BYTES", 128)
    result = files.search(tmp_path, "test", ".")
    assert result["skipped"] == 1
    assert [r["path"] for r in result["results"]] == ["a.md", "b.md", "x.md"]
    assert files.search(tmp_path, "test", ".", max_results=1)["truncated"]
    monkeypatch.setattr(files, "MAX_ITEMS", 1)
    assert files.listing(tmp_path, ".")["truncated"]
    assert files.search(tmp_path, "test", ".")["truncated"]


def test_link_target_is_never_read(tmp_path, monkeypatch):
    target = tmp_path / "folder"
    target.mkdir()
    (target / "file.txt").write_text("Not part of a search", encoding="utf-8")
    original = files._link
    monkeypatch.setattr(files, "_link", lambda item: item == target or original(item))
    assert not files.listing(tmp_path, ".")["entries"]
    assert files.search(tmp_path, "search", ".")["results"] == []
    with pytest.raises(ValueError, match="protected"):
        files.read(tmp_path, "folder/file.txt")


def test_binary_and_large_text_never_return_partial_success(tmp_path):
    target = tmp_path / "large.txt"
    target.write_bytes(b"x" * (files.MAX_FILE + 1))
    with pytest.raises(ValueError, match="limit"):
        files.read(tmp_path, "large.txt")
    assert files.search(tmp_path, "x", ".")["skipped"] == 1
    target.write_bytes(b"x\x00")
    with pytest.raises(ValueError, match="Binary"):
        files.read(tmp_path, str(Path("large.txt")))
