"""Synthetic stderr only. No connector, user configuration or external service."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys

import pytest

from app.remote import cloudflared_windows as windows

STATUS = b"quick tunnel provisioning failed with status "


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (STATUS + b"429\n", "quick_rate_limit"),
        (STATUS + b"429: [10] private\r\n", "quick_rate_limit"),
        (STATUS + b"403: " + STATUS + b"429\n", "quick_rejected"),
        (STATUS + b"499", "quick_rejected"),
        (STATUS + b"503\r\n", "quick_unavailable"),
        (b"failed to request quick Tunnel: Post https://private.invalid", "quick_unavailable"),
        (b"failed to read quick-tunnel response: EOF", "quick_unavailable"),
        (b"", "quick_setup"),
        (b"\xff\xfe\n" + STATUS + b"429", "quick_setup"),
        (b"quick tunnel provisioning failed: " + STATUS + b"429", "quick_setup"),
        (STATUS + b"4290", "quick_setup"),
        (STATUS + b"42", "quick_setup"),
        (STATUS + b"300", "quick_setup"),
        (STATUS + b"500abc", "quick_setup"),
    ],
)
def test_recognize_only_the_fixed_first_prefix(data, expected):
    stream = BytesIO(data)
    assert windows._startup_code(stream) == expected
    assert stream.tell() <= len(STATUS) + 4


def test_fragmented_stderr_and_large_body_are_drained_without_logging(tmp_path, capfd, caplog):
    read, write = os.pipe()
    reader = windows._Stderr(read)
    reader.start()
    try:
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                "-S",
                "-c",
                f"import os\nfor c in {STATUS!r} + b'429:': os.write(2, bytes([c]))\n"
                "os.write(2, b'https://private.invalid/' * 200000)",
            ],
            env={"SystemRoot": os.environ.get("SystemRoot", ""), "HOME": str(tmp_path)},
            cwd=tmp_path,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=write,
            check=True,
            timeout=10,
        )
    finally:
        os.close(write)
        reader.join(timeout=2)
    assert not reader.is_alive()
    assert reader.code == "quick_rate_limit"
    assert "private.invalid" not in repr(vars(reader)) + caplog.text + str(capfd.readouterr())
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 handle allowlist and job")
def test_windows_inherits_only_redirected_streams_and_cleans_up_on_exit(tmp_path, capfd):
    import win32event

    # An unrelated inheritable event must stay inaccessible to the child.
    event = win32event.CreateEvent(None, True, False, None)
    os.set_handle_inheritable(int(event), True)
    script = f"""
import ctypes, os
ctypes.windll.kernel32.SetEvent(ctypes.c_void_p({int(event)}))
assert os.read(0, 1) == b''
os.write(1, {STATUS!r} + b'429\\n')
os.write(2, {STATUS!r} + b'503: ' + b'private.invalid' * 200000)
raise SystemExit(1)
"""
    try:
        child = windows.launch(
            Path(sys._base_executable), ["-I", "-B", "-S", "-c", script], tmp_path
        )
        with ThreadPoolExecutor(1) as pool:
            try:
                assert (
                    win32event.WaitForSingleObject(child._handle, 10000) == win32event.WAIT_OBJECT_0
                )
                assert not child.alive()
                result = pool.submit(child.startup_error)
            finally:
                child.close()
            assert result.result(timeout=5) == "quick_unavailable"
        assert win32event.WaitForSingleObject(event, 0) == win32event.WAIT_TIMEOUT
        assert capfd.readouterr() == ("", "")
        assert "private.invalid" not in repr(vars(child))
        assert not list(tmp_path.iterdir())
    finally:
        event.Close()


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 job and pipe lifetime")
def test_stopping_a_silent_child_releases_the_reader(tmp_path):
    child = windows.launch(
        Path(sys._base_executable),
        ["-I", "-B", "-S", "-c", "import time; time.sleep(20)"],
        tmp_path,
    )
    child.close()
    assert not child._stderr.is_alive()
    assert child.startup_error() == "quick_setup"


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 CreateProcessW error path")
def test_failed_launch_closes_the_pipe(tmp_path, monkeypatch):
    readers = []
    start = windows._Stderr.start

    def observe_start(reader):
        start(reader)
        readers.append(reader)

    monkeypatch.setattr(windows._Stderr, "start", observe_start)
    with pytest.raises(windows.TunnelError, match="^launch$"):
        windows.launch(tmp_path / "missing.exe", [], tmp_path)
    (reader,) = readers
    reader.join(timeout=2)
    assert not reader.is_alive()
    assert reader.code == "quick_setup"
