"""Development caches must be disposable independently of each installation."""

import io
import os
import subprocess
import sys
from hashlib import sha256
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest


@pytest.fixture
def paths(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from desktop import cache_paths

    return cache_paths


@pytest.fixture
def build(paths):
    from desktop import prepare_runtime

    return prepare_runtime


def test_main_checkout_and_source_archive_need_no_git(paths, tmp_path, monkeypatch):
    root = tmp_path.resolve() / "工作 区"
    monkeypatch.setattr(paths.subprocess, "check_output", Mock(side_effect=AssertionError))
    expected = root / ".local/cleanup/main/browser"
    assert paths.cache_dir("browser", root=root) == expected
    (root / ".git").mkdir(parents=True)
    assert paths.cache_dir("browser", root=root) == expected
    assert not (root / ".local").exists()


def test_linked_worktrees_share_only_the_cleanup_root(paths, tmp_path, monkeypatch):
    base = tmp_path.resolve()
    primary = base / "项目 空间"
    common = primary / ".git"
    worktrees = [base / "test", base / "preview"]
    for worktree in worktrees:
        worktree.mkdir()
        (worktree / ".git").touch()

    def git(command, **kwargs):
        assert not any(k.startswith("GIT_") for k in kwargs["env"])
        checkout = Path(command[2])
        assert checkout in worktrees
        return f"{common}\n{common / 'worktrees' / checkout.name}\n"

    monkeypatch.setenv("GIT_DIR", str(base / "other"))
    monkeypatch.setattr(paths.subprocess, "check_output", git)
    a, b = (paths.cache_dir(root=root) for root in worktrees)
    assert a.parent == b.parent == paths.cache_dir(root=primary).parent
    assert a != b and a.name != "main"
    assert paths.cache_dir("installer", root=worktrees[0]) == a / "installer"


def test_no_crossing_into_submodules_or_unavailable_repositories(paths, tmp_path, monkeypatch):
    root = tmp_path.resolve()
    (root / ".git").touch()
    git = Mock(return_value=f"{root}/.git/modules/lib\n{root}/.git/modules/lib\n")
    monkeypatch.setattr(paths.subprocess, "check_output", git)
    assert paths.cache_dir(root=root) == root / ".local/cleanup/main"
    git.side_effect = FileNotFoundError()
    assert paths.cache_dir(root=root) == root / ".local/cleanup/main"


def test_reject_non_directories_and_nested_names(paths, tmp_path):
    for invalid in ("", ".", "..", "a/b", str(tmp_path)):
        with pytest.raises(ValueError):
            paths.cache_dir(invalid, root=tmp_path)
    folder = paths.cache_dir(root=tmp_path)
    folder.mkdir(parents=True)
    (folder / "browser").touch()
    with pytest.raises(RuntimeError):
        paths.cache_dir("browser", root=tmp_path)


def test_dont_follow_cache_links(paths, tmp_path):
    target = tmp_path / "data"
    target.mkdir()
    try:
        (tmp_path / ".local").symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("No symlink privileges")
    with pytest.raises(RuntimeError):
        paths.cache_dir("browser", root=tmp_path)
    assert not list(target.iterdir())


@pytest.mark.parametrize("untracked", ["backend/app/services/lookup.py", "backend/migrations/versions/new.py"])
def test_packaging_rejects_untracked_backend_modules_without_scooping_up_private_files(
    paths, tmp_path, monkeypatch, untracked
):
    from desktop import package

    for key in list(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    monkeypatch.setattr(package, "ROOT", tmp_path)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text("developer_only.py\n")
    for name in (untracked, "backend/app/developer_only.py", "backend/app/private.env", "plugins/local/tool.py"):
        file = tmp_path / name
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_text("# fixture")
    with pytest.raises(ValueError, match="Untracked backend release source"):
        package.release_sources()
    subprocess.run(["git", "add", "--", untracked], cwd=tmp_path, check=True)
    assert package.release_sources() == [untracked]


def test_build_inputs_control_cache_and_explicit_override_wins(build, paths, tmp_path, monkeypatch):
    from desktop import package

    monkeypatch.setattr(build, "cache_dir", lambda name: paths.cache_dir(name, root=tmp_path))
    monkeypatch.setattr(build, "input_key", lambda: "a" * 64)
    default = build.default_cache()
    assert package.default_cache() == default
    monkeypatch.setattr(build, "input_key", lambda: "b" * 64)
    assert package.default_cache() != default
    custom = tmp_path.resolve() / "custom cache"
    prepare = Mock()
    monkeypatch.setattr(build, "prepare_encoder", prepare)
    monkeypatch.setattr(sys, "argv", ["prepare_runtime.py", "--model-only", "--cache", str(custom)])
    build.main()
    prepare.assert_called_once_with(custom / "bge", build.ROOT / ".local/memory-models/bge")
    payload = Mock()
    monkeypatch.setattr(package, "create_payload", payload)
    monkeypatch.setattr(package, "verify", lambda cache: cache / "runtime")
    monkeypatch.setattr(sys, "argv", ["package.py", "--cache", str(custom), "--payload-only"])
    package.main()
    payload.assert_called_once_with(custom / "runtime", custom / "payload.zip")


def test_standalone_installer_check_can_start_with_an_empty_cache(paths, tmp_path, monkeypatch):
    from desktop import verify_release

    setup = tmp_path / "setup.exe"
    setup.write_bytes(b"fixture")
    setup.with_suffix(".exe.sha256").write_text(verify_release.digest(setup))
    proof = tmp_path / "retained"
    proof.touch()

    def check(_setup, case, **kwargs):
        assert case.is_dir()
        assert case.parent == paths.cache_dir("installer", root=tmp_path)
        (case / "scratch").touch()

    monkeypatch.setattr(verify_release, "cache_dir", lambda name: paths.cache_dir(name, root=tmp_path))
    monkeypatch.setattr(verify_release, "test_install", check)
    monkeypatch.setattr(sys, "argv", ["verify_release.py", "--setup", str(setup)])
    verify_release.main()
    assert not list(paths.cache_dir("installer", root=tmp_path).iterdir())
    assert setup.exists() and proof.exists()


def test_interrupted_download_never_publishes_a_partial_asset(build, tmp_path, monkeypatch):
    path = tmp_path / "asset"
    expected = sha256(b"whole").hexdigest()
    first = io.BytesIO()
    first.read = Mock(side_effect=[b"truncated", IncompleteRead(b"part")])
    opened = Mock(side_effect=[first, io.BytesIO(b"whole")])
    monkeypatch.setattr(build, "urlopen", opened)

    def on_retry(seconds):
        assert seconds == 1 and not path.exists()

    monkeypatch.setattr(build, "sleep", on_retry)
    assert build.fetch(path, "fixture", expected).read_bytes() == b"whole"
    assert build.fetch(path, "fixture", expected) == path
    assert opened.call_count == 2
    assert list(tmp_path.iterdir()) == [path]


def test_bad_hash_is_never_published_or_reused(build, tmp_path, monkeypatch):
    path = tmp_path / "asset"
    monkeypatch.setattr(build, "urlopen", Mock(return_value=io.BytesIO(b"bad")))
    with pytest.raises(ValueError, match="SHA-256"):
        build.fetch(path, "fixture", "mismatch")
    assert not list(tmp_path.iterdir())
    path.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="SHA-256"):
        build.fetch(path, "fixture", "mismatch")
    assert path.read_bytes() == b"corrupt"


@pytest.mark.parametrize("code,attempts", [(503, 3), (404, 1)])
def test_transient_errors_only_have_bounded_retries(build, tmp_path, monkeypatch, code, attempts):
    opened = Mock(side_effect=HTTPError("fixture", code, "error", {}, None))
    monkeypatch.setattr(build, "urlopen", opened)
    monkeypatch.setattr(build, "sleep", Mock())
    with pytest.raises(HTTPError):
        build.fetch(tmp_path / "asset", "fixture", "hash")
    assert opened.call_count == attempts
    assert not list(tmp_path.iterdir())
