"""Win32 process lifetime and loopback ownership checks for optional connectors."""

from collections.abc import Callable
from contextlib import ExitStack, contextmanager
import ctypes
from ctypes import wintypes as wt
import os
from pathlib import Path
import re
import subprocess
from threading import Thread
from typing import BinaryIO

from .cloudflared import TunnelError


@contextmanager
def lock_program(program: Path):
    """Keep verified files readable and deny changes or replacement until released."""
    import pywintypes
    import win32file

    try:
        handle = win32file.CreateFile(
            str(program),
            win32file.GENERIC_READ,
            win32file.FILE_SHARE_READ,
            None,
            win32file.OPEN_EXISTING,
            win32file.FILE_ATTRIBUTE_NORMAL,
            None,
        )
    except pywintypes.error:
        raise TunnelError("storage") from None
    try:
        yield
    finally:
        handle.Close()


def owns_connection(port: int, peer: int, pid: int) -> bool:
    from app.desktop_windows import _client_pid

    # The two halves of an established connection have opposite local/remote ports.
    return _client_pid(port, peer) == pid


def _environment(folder: Path, windows: str, system: str) -> dict[str, str]:
    env = dict.fromkeys(
        # Windows OpenSSH requires PROGRAMDATA at startup, including with -F none.
        ("USERPROFILE", "HOME", "PROGRAMDATA", "APPDATA", "LOCALAPPDATA", "TMP", "TEMP", "TMPDIR"),
        str(folder),
    )
    return dict(
        env,
        HOMEDRIVE=folder.drive,
        HOMEPATH=str(folder)[len(folder.drive) :],
        SystemRoot=windows,
        WINDIR=windows,
        PATH=system,
    )


class _StartupInfoEx(ctypes.Structure):
    _fields_ = [
        ("cb", wt.DWORD),
        ("lpReserved", wt.LPWSTR),
        ("lpDesktop", wt.LPWSTR),
        ("lpTitle", wt.LPWSTR),
        ("dwX", wt.DWORD),
        ("dwY", wt.DWORD),
        ("dwXSize", wt.DWORD),
        ("dwYSize", wt.DWORD),
        ("dwXCountChars", wt.DWORD),
        ("dwYCountChars", wt.DWORD),
        ("dwFillAttribute", wt.DWORD),
        ("dwFlags", wt.DWORD),
        ("wShowWindow", wt.WORD),
        ("cbReserved2", wt.WORD),
        ("lpReserved2", wt.LPVOID),
        ("hStdInput", wt.HANDLE),
        ("hStdOutput", wt.HANDLE),
        ("hStdError", wt.HANDLE),
        ("lpAttributeList", wt.LPVOID),
    ]


class _ProcessInfo(ctypes.Structure):
    _fields_ = [("process", wt.HANDLE), ("thread", wt.HANDLE), ("pid", wt.DWORD), ("tid", wt.DWORD)]


def _startup_code(stderr: BinaryIO) -> str:
    """Only the pinned CLI's first prefix is trusted. The suffix can contain response data."""
    prefix = b"quick tunnel provisioning failed with status "
    head = stderr.readline(len(prefix) + 4)
    if head.startswith(
        (b"failed to request quick Tunnel:", b"failed to read quick-tunnel response:")
    ):
        return "quick_unavailable"
    status = head[len(prefix) :]
    if not head.startswith(prefix) or not re.fullmatch(rb"[45][0-9]{2}[:\r\n]?", status):
        return "quick_setup"
    if status.startswith(b"429"):
        return "quick_rate_limit"
    return "quick_rejected" if status.startswith(b"4") else "quick_unavailable"


class _Reader(Thread):
    """Use one pipe per connector. Drain it even after the parser returns."""

    def __init__(self, fd: int, consume: Callable[[BinaryIO], None]):
        super().__init__(target=self._drain, args=(fd, consume), daemon=True)

    @staticmethod
    def _drain(fd: int, consume: Callable[[BinaryIO], None]) -> None:
        try:
            with os.fdopen(fd, "rb") as stream:
                consume(stream)
                while stream.read1(16384):
                    pass
        except OSError:
            pass


class _Stderr(_Reader):
    def __init__(self, fd: int):
        super().__init__(fd, self._classify)
        self.code = "quick_setup"

    def _classify(self, stderr: BinaryIO) -> None:
        self.code = _startup_code(stderr)


class Process:
    def __init__(self, job, handle, pid: int, reader: _Reader):
        self._job = job
        self._handle = handle
        self.pid = pid
        self._reader = reader
        self._stderr = reader if isinstance(reader, _Stderr) else None

    def alive(self) -> bool:
        import win32event

        # An SSH forward must keep its registration channel open for address changes.
        if self._stderr is None and not self._reader.is_alive():
            return False
        return win32event.WaitForSingleObject(self._handle, 0) == win32event.WAIT_TIMEOUT

    def startup_error(self) -> str:
        """After an early exit, give the reader time to consume the final write."""
        if self._stderr is None:
            return "ssh_connect"
        self._stderr.join(timeout=1)
        return self._stderr.code

    def close(self) -> None:
        import win32event

        # Closing this private job also covers unexpected host death, including during startup.
        self._job.Close()
        try:
            win32event.WaitForSingleObject(self._handle, win32event.INFINITE)
        finally:
            self._handle.Close()
            self._reader.join(timeout=1)


def launch(
    program: Path,
    args: list[str],
    folder: Path,
    *,
    stdout: Callable[[BinaryIO], None] | None = None,
) -> Process:
    """Attach at creation. There is no unowned child between CreateProcess and assignment."""
    import msvcrt
    import pywintypes
    import win32api
    import win32job
    import win32con

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wt.HANDLE
    raw_job = kernel.CreateJobObjectW(None, None)
    if not raw_job:
        raise TunnelError("launch")
    job = pywintypes.HANDLE(raw_job)
    try:
        limits = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
        limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, limits)
        env = _environment(folder, win32api.GetWindowsDirectory(), win32api.GetSystemDirectory())
        block = "\0".join(f"{key}={env[key]}" for key in sorted(env, key=str.upper)) + "\0"
        command = subprocess.list2cmdline([str(program), *args])

        size = ctypes.c_size_t()
        kernel.InitializeProcThreadAttributeList(None, 2, 0, ctypes.byref(size))
        attributes = ctypes.create_string_buffer(size.value)
        if not kernel.InitializeProcThreadAttributeList(attributes, 2, 0, ctypes.byref(size)):
            raise TunnelError("launch")
        with ExitStack() as stack:
            stack.callback(kernel.DeleteProcThreadAttributeList, attributes)
            null = stack.enter_context(open(os.devnull, "r+b", buffering=0))
            read, write = os.pipe()
            stack.callback(os.close, write)
            try:
                reader = _Stderr(read) if stdout is None else _Reader(read, stdout)
                reader.start()
            except BaseException:
                os.close(read)
                raise

            # PROC_THREAD_ATTRIBUTE_JOB_LIST and HANDLE_LIST. Never inherit the host's stdio.
            job_handle = wt.HANDLE(int(job))
            handles = (wt.HANDLE * 2)(
                msvcrt.get_osfhandle(null.fileno()), msvcrt.get_osfhandle(write)
            )
            for key, value in ((0x2000D, job_handle), (0x20002, handles)):
                if not kernel.UpdateProcThreadAttribute(
                    attributes, 0, key, ctypes.byref(value), ctypes.sizeof(value), None, None
                ):
                    raise TunnelError("launch")
            info = _StartupInfoEx(
                cb=ctypes.sizeof(_StartupInfoEx),
                lpAttributeList=ctypes.addressof(attributes),
                dwFlags=subprocess.STARTF_USESTDHANDLES,
                hStdInput=handles[0],
                hStdOutput=handles[0] if stdout is None else handles[1],
                hStdError=handles[1] if stdout is None else handles[0],
            )
            proc = _ProcessInfo()
            flags = subprocess.CREATE_NO_WINDOW | win32con.CREATE_UNICODE_ENVIRONMENT | 0x80000
            for handle in handles:
                os.set_handle_inheritable(handle, True)
            if not kernel.CreateProcessW(
                str(program),
                ctypes.create_unicode_buffer(command),
                None,
                None,
                True,  # Only the two temporary handles in HANDLE_LIST.
                flags,
                ctypes.create_unicode_buffer(block),
                str(folder),
                ctypes.byref(info),
                ctypes.byref(proc),  # EXTENDED_STARTUPINFO_PRESENT
            ):
                raise TunnelError("launch")
            win32api.CloseHandle(proc.thread)
            return Process(job, pywintypes.HANDLE(proc.process), proc.pid, reader)
    except Exception:
        job.Close()
        raise TunnelError("launch") from None
