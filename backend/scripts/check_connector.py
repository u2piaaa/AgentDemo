"""Optional Windows check of the pinned CLI against a rejecting loopback control service."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import sys
import tempfile
from threading import Thread
import time

ROOT = Path(__file__).resolve().parents[2]
CASES = {429: "quick_rate_limit", 403: "quick_rejected", 503: "quick_unavailable"}


def exercise(home: Path, source: Path, control: ThreadingHTTPServer):
    from app.core.loopback import listeners
    from app.remote import cloudflared, cloudflared_windows as windows, tunnel

    # Recheck the local control endpoint override whenever the pinned binary changes.
    if cloudflared.CONNECTOR_VERSION != "2026.12.2":
        raise RuntimeError("Review --quick-service support for the new connector first")
    cloudflared.verify(source)
    program = cloudflared.program_path(home, install=True)
    shutil.copyfile(source, program)
    endpoint = f"http://127.0.0.1:{control.server_port}"
    for transport in ("auto", "http2"):
        for status, expected in CASES.items():
            control.status = status
            control.requests = []
            # Reserve an empty origin owned by this check. No application or database runs.
            with listeners(0) as origin, tempfile.TemporaryDirectory(dir=home) as tmp:
                port = origin[0].getsockname()[1]
                args = tunnel._arguments(port, tunnel._metrics_port(port), transport)
                args.extend(["--quick-service", endpoint])
                with windows.lock_program(program):
                    cloudflared.verify(program)
                    child = windows.launch(program, args, Path(tmp))
                try:
                    deadline = time.monotonic() + 15
                    while child.alive():
                        if time.monotonic() > deadline:
                            raise TimeoutError("The connector did not exit after rejection")
                        time.sleep(0.05)
                    if child.startup_error() != expected or control.requests != ["/tunnel"]:
                        raise RuntimeError(f"Unexpected {transport} result for {status}")
                finally:
                    child.close()
            print(f"PASS {transport} {status} one loopback request, classified and closed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("connector", type=Path, help="Existing verified Windows x64 cloudflared")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("This check requires Windows x64.")
    sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]
    from desktop.cache_paths import cache_dir

    class Reject(BaseHTTPRequestHandler):
        def do_POST(self):
            self.server.requests.append(self.path)
            self.send_response(self.server.status)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_):
            pass

    scratch = cache_dir("connector")
    scratch.mkdir(exist_ok=True, parents=True)
    with (
        tempfile.TemporaryDirectory(dir=scratch) as directory,
        ThreadingHTTPServer(("127.0.0.1", 0), Reject) as control,
    ):
        worker = Thread(target=control.serve_forever, daemon=True)
        worker.start()
        try:
            exercise(Path(directory), args.connector, control)
        finally:
            control.shutdown()
            worker.join()


if __name__ == "__main__":
    main()
