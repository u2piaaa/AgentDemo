"""Exercise the real installer and Windows host against an entirely disposable profile."""

import argparse
import json
import secrets
import shutil
import socket
import subprocess
import threading
import time
from contextlib import contextmanager, nullcontext
from hashlib import file_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

if __package__:
    from .cache_paths import ROOT, cache_dir
else:
    from cache_paths import ROOT, cache_dir

CHECKS = ROOT / "desktop/Checks/bin/Release/net48/win-x64/AgentDemo.Checks.exe"
LOCAL = build_opener(ProxyHandler({}))


def require(value, message):
    if not value:
        raise RuntimeError(message)


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def ports():
    with socket.socket() as a, socket.socket() as b:
        for sock in (a, b):
            sock.bind(("127.0.0.1", 0))
        return a.getsockname()[1], b.getsockname()[1]


def inactive(port):
    with socket.socket() as sock:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", port)) != 0


def install(setup, directory, listening, *args, expected=0, hold_executable=False):
    command = [
        setup, "--quiet", "--sandbox", directory, "--ports", *map(str, listening), *args,
    ]
    # Reproduce a short-lived Windows file handle immediately after a real shutdown.
    with (directory / "app/AgentDemo.exe").open("rb") if hold_executable else nullcontext():
        proc = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        if hold_executable:
            try:
                proc.wait(timeout=1.2)
            except subprocess.TimeoutExpired:
                pass
    try:
        _, stderr = proc.communicate(timeout=150)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        raise
    code = stderr.decode("ascii", "replace").strip()
    detail = code if code.startswith("AGENTDEMO_SETUP ") else "no diagnostic code"
    require(proc.returncode == expected,
            f"Installer expected {expected}, returned {proc.returncode} ({detail})")


@contextmanager
def serve(directory, first=False, checks=CHECKS):
    app = directory / "app"
    start = time.monotonic()
    proc = subprocess.Popen([checks, "--host", app], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    stages = []
    ready = False
    try:
        for line in proc.stdout:
            step = line.strip().decode("ascii", "replace")
            if step == "READY":
                ready = True
                break
            stages.append(step)
        else:
            raise RuntimeError("Start failed " + str(stages))
        require(("STAGE INITIALIZING" in stages) == first, "Unexpected attempt to initialize data")
        print(f"Ready in {time.monotonic() - start:.1f}s " + ", ".join(stages), flush=True)
        yield
    finally:
        proc.stdin.close()  # Simulate losing the launching terminal.
        code = proc.wait(timeout=90)
        if ready:
            require(code == 0, f"Failed to close the native host ({code})")


def api(port, path, token="", data=None, stream=False):
    request = Request(
        f"http://127.0.0.1:{port}/api/{path}", data=json.dumps(data).encode() if data else None,
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + token},
    )
    with LOCAL.open(request, timeout=30) as response:
        if stream:
            return response.read().decode("utf-8")
        return json.load(response)


def test_api_probes(app):
    seen = []
    paths = {
        "models": {"api-key": "main-key"},
        "responses": {"api-key": "main-key"},
        "messages": {"x-api-key": "second-key"},
        "chat/completions": {},
        "vectors": {"authorization": "Bearer embed-key"},
        "rank": {"authorization": "Bearer rank-key"},
        "search": {"x-subscription-token": "web-key"},
        "custom": {"authorization": "Bearer extra-key"},
    }

    class Probe(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def respond(self, payload):
            self.send_response(200)
            if isinstance(payload, list):
                self.send_header("Content-Type", "text/event-stream")
                text = "".join("data: " + json.dumps(part) + "\n\n" for part in payload)
            else:
                self.send_header("Content-Type", "application/json")
                text = json.dumps(payload)
            self.end_headers()
            self.wfile.write(text.encode())

        def do_GET(self):
            seen.append((self.path.removeprefix("/probe/"), dict(self.headers.items())))
            self.respond({"data": [{"id": "First"}, {"id": "Second"}, {"id": "not\nvalid"}]})

        def do_POST(self):
            key = self.path.removeprefix("/probe/")
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((key, dict(self.headers.items())))
            if key == "responses":
                require(body["input"] == [{"role": "user", "content": "Reply OK."}]
                        and body["store"] is False, "Non-static probe content")
                self.respond([{"type": "response.output_text.delta", "delta": "OK"},
                              {"type": "response.completed", "response": {"status": "completed"}}])
            elif key == "messages":
                self.respond([{"type": "content_block_delta", "delta": {"type": "text_delta", "text": "OK"}},
                              {"type": "message_delta", "delta": {"stop_reason": "end_turn"}},
                              {"type": "message_stop"}])
            elif key == "vectors":
                require(body == {"model": "Embed", "input": ["AgentDemo"], "dimensions": 768}, "Probe dimensions")
                self.respond({"data": [{"index": 0, "embedding": [1] * 768}]})
            elif key == "rank":
                require(body["documents"] == ["blue", "red"] and "return_documents" not in body,
                        "Rerank diagnostic format")
                self.respond({"results": [{"index": 0, "relevance_score": 1}, {"index": 1, "relevance_score": 0}]})
            elif key == "search":
                require(body == {"q": "AgentDemo", "count": 1}, "Unexpected diagnostic search")
                self.respond({"web": {"results": [{"url": "https://example.org/a", "title": "ok"}]}})
            else:
                self.respond([{"choices": [{"delta": {"content": "OK"}, "finish_reason": "stop"}]}])

    with ThreadingHTTPServer(("127.0.0.1", 0), Probe) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            subprocess.run([CHECKS, "--sandbox-probes", app, str(server.server_port)],
                           check=True, timeout=180)
        finally:
            server.shutdown()
            worker.join(timeout=5)
    require([p for p, _ in seen] == list(paths), "Unexpected connection test endpoint or retry")
    for path, headers in seen:
        keys = {k.lower(): v for k, v in headers.items()
                if k.lower() in {"authorization", "x-api-key", "api-key", "x-subscription-token"}}
        require(keys == paths[path], "Credential mismatch on " + path)
    print("PASS native model list, seven single-service drafts and shared protocol implementations.")


@contextmanager
def test_model(app, port, existing_profile=None):
    calls = []

    class Model(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append((self.path, body["model"], self.headers.get("Authorization")))
            kind = "application/json"
            if self.path == "/vector/embeddings":
                content = json.dumps({"data": [
                    {"index": i, "embedding": [1.0] + [0.0] * 1535} for i in range(len(body["input"]))
                ]})
            elif self.path == "/rerank":
                content = json.dumps({"results": [
                    {"index": i, "relevance_score": 1 / (1 + i)} for i in range(len(body["documents"]))
                ]})
            elif body.get("tools"):
                names = [entry["function"]["name"] for entry in body["tools"]]
                require("list_dir" in names and not body["stream"], "Missing local tool offer")
                content = json.dumps({"choices": [{
                    "message": {"role": "assistant", "content": "", "tool_calls": [{
                        "type": "function", "id": "read_directory",
                        "function": {"name": "list_dir", "arguments": json.dumps({"path": "plugins"})},
                    }]}, "finish_reason": "tool_calls",
                }]})
            else:
                kind = "text/event-stream"
                event = {"choices": [{"delta": {"content": "Local-Cedar-291"}}]}
                content = "data: " + json.dumps(event) + "\n\ndata: [DONE]\n\n"
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.end_headers()
            self.wfile.write(content.encode())

    # Deliberately hold the preferred PostgreSQL port across an upgrade and restart.
    with ThreadingHTTPServer(("127.0.0.1", port), Model) as server:
        if existing_profile is None:
            subprocess.run([CHECKS, "--sandbox-services", app, str(port)], check=True)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield
            def expected(path, role):
                return (path, role + "Fixture", f"Bearer test-{port}-{role}")
            require(calls == [
                ("/v1/chat/completions", "OfflineFixture", None),
                expected("/second/chat/completions", "Secondary"),
                *[expected("/vector/embeddings", "Embedding")] * 3,
                expected("/rerank", "Rerank"),
                expected("/main/chat/completions", "Primary"),
                *[expected("/main/chat/completions", "Primary")] * 2,  # proposal, then answer
            ], "Incorrect model service route, credential or call count")
            if existing_profile:
                path, original = existing_profile
                require(digest(path) == original, "Opening old model settings changed the encrypted profile")
            print("PASS five independent service roles, explicit semantic index and reranking.")
        finally:
            server.shutdown()
            worker.join(timeout=5)
            subprocess.run([CHECKS, "--sandbox-model", app, "reset"], check=True)


def test_services(ui, token):
    catalog = api(ui, "workspace/models", token)
    require(catalog["embedding_host"] == catalog["rerank_host"] == "127.0.0.1",
            "Missing vector services")
    require("test-" not in str(catalog) and "/vector" not in str(catalog),
            "Private model settings leaked")
    second = api(ui, "conversations/chat/stream", token, {
        "message": "你好", "workspace": {"model_ids": ["openai"], "tools_enabled": False},
    }, stream=True)
    require("Local-Cedar-291" in second and "event: done" in second, "Second service failed")
    sources = [api(ui, "workspace/items", token, {
        "title": "月光" + name, "content": "月光项目" + text, "embed": True,
    }) for name, text in [("日期", "预计周三交付。"), ("地点", "交付地点在上海。")]]
    require(all(s["retrieval_mode"] == "hybrid" for s in sources), "Vector index was not built")
    answer = api(ui, "conversations/chat/stream", token, {
        "message": "月光项目的交付地点和日期是什么？",
        "workspace": {"scope": {"mode": "items", "item_ids": [s["id"] for s in sources]},
                      "model_ids": ["default"], "semantic": True, "tools_enabled": False},
    }, stream=True)
    require("Local-Cedar-291" in answer and "event: done" in answer and "test-" not in answer,
            "Semantic answer or model isolation failed")


def done_event(stream):
    for part in stream.replace("\r\n", "\n").split("\n\n"):
        if "event: done\n" in part:
            return json.loads(part.split("data: ", 1)[1])
    raise ValueError("Tool workflow ended without a completion event")


def await_tool(port, token):
    prompt = "使用目录工具查看已安装的插件"
    stream = api(port, "conversations/chat/stream", token, {
        "message": prompt, "workspace": {
            "model_ids": ["default"], "agent_mode": True, "tools_enabled": True, "agent_steps": 1,
        },
    }, stream=True)
    saved = done_event(stream)
    call, = saved["tool_calls"]
    require(call["tool_name"] == "list_dir" and call["arguments"] == {"path": "plugins"},
            "Unexpected proposal")
    require(call["result"]["approval_required"] and saved["agent_run"]["stage"] == "approval"
            and not saved["agent_run"]["completed"] and "event: token" not in stream, "Premature action")
    return {
        "approval_id": call["approval_id"], "conversation_id": saved["conversation_id"],
        "tool_name": call["tool_name"], "arguments": call["arguments"], "message": prompt,
    }


def resume_tool(port, token, request):
    messages = api(port, "conversations/" + request["conversation_id"] + "/messages", token)
    require(messages[-1]["id"] == request["approval_id"], "Restart lost pending approval")
    require("dispatch_signature" not in str(messages), "Private approval state exposed")
    route = "conversations/chat/confirm/stream"
    stream = api(port, route, token, request, stream=True)
    saved = done_event(stream)
    call, = saved["tool_calls"]
    require(call["result"]["status"] == "success" and "web_search" in str(call["result"]["output"])
            and call["confirmed_approval_id"] == request["approval_id"], "Plugin execution failed")
    require(saved["agent_run"]["completed"] == 1 and saved["agent_run"]["stop_code"] == "step_limit"
            and "Local-Cedar-291" in stream, "Tool budget was not restored")
    try:
        api(port, route, token, request, stream=True)
    except HTTPError as error:
        require(error.code == 409, "Expected a spent approval")
    else:
        raise ValueError("An approval was accepted twice")
    print("PASS approved plugin read after host and database restart, duplicate rejected.", flush=True)


def test_install(setup, directory, browser=False, previous=None):
    root = directory / "中文 空间"
    listening = ports()
    ui, api_port = listening
    account = {"username": "desktop_" + secrets.token_hex(5), "password": secrets.token_hex(24)}
    title = "双端验证 · 月光 🌙"
    initial = previous or ROOT
    first_setup = setup
    if previous:
        first_setup = previous / ".local/releases/AgentDemo-Setup.exe"
        require(digest(first_setup) == first_setup.with_suffix(".exe.sha256").read_text().split()[0],
                "Previous installer digest mismatch")
        require(digest(first_setup) != digest(setup), "Expected a different previous installer")
    initial_checks = initial / CHECKS.relative_to(ROOT)
    install(first_setup, root, listening)
    app = root / "app"
    personal = root / "data/Personal/.local/postgres"
    exe = app / "AgentDemo.exe"
    original = digest(exe)
    require(not personal.exists(), "Installer shipped runtime data")
    if not previous:
        test_api_probes(app)

    def check_browser(phase):
        if browser:
            subprocess.run([
                "node", (initial if phase == "first" else ROOT) / "frontend/qa/offline.mjs", f"http://127.0.0.1:{ui}/", phase,
            ], check=True, timeout=120)

    with serve(root, first=True, checks=initial_checks):
        check_browser("first")
        attached = api(api_port, "auth/register", data=account)
        other = api(ui, "auth/login", data=account)
        require(attached["token"] != other["token"], "Both sessions use the same token")
        require(attached["user"]["id"] == other["user"]["id"], "User mismatch")
        token = attached["token"]
        tools = api(ui, "tools", token)
        require("mcp.fetch.fetch" in [t["name"] for t in tools], "Missing bundled Fetch MCP")
        conversation = api(ui, "conversations", token, {"title": title})
        chat_id = conversation["id"]
        require(api(api_port, "conversations", other["token"])[0]["title"] == title, "UTF-8 mismatch")
        events = api(ui, "conversations/chat/stream", token, {
            "message": "查找资料中的月光", "conversation_id": chat_id, "workspace": {"model_ids": ["local"]},
        }, stream=True)
        require("event: done" in events and "event: token" in events and "event: error" not in events,
                "Local chat failed")
        install(setup, root, listening, expected=3)
        require(api(ui, "health/ready")["status"] == "ready", "Running workspace disturbed")
    pg_port = int((personal / "desktop-port").read_text())
    require(all(inactive(p) for p in (*listening, pg_port)), "A listener outlived the host")
    identity = digest(personal / "connection.json")
    old_profile = None
    if previous:
        subprocess.run([initial_checks, "--sandbox-services", app, str(pg_port)], check=True)
        settings, = (root / "data/Profiles").glob("*/models.dat")
        old_profile = settings, digest(settings)
    broken = directory / "incomplete.exe"
    shutil.copy2(setup, broken)
    with broken.open("r+b") as stream:
        stream.seek(-160, 2)
        byte = stream.read(1)
        stream.seek(-1, 1)
        stream.write(bytes([byte[0] ^ 1]))
    install(broken, root, listening, expected=2)
    require(exe.is_file() and digest(exe) == original, "Damaged installer changed current release")
    unexpected = app / "keep-this-note.txt"
    unexpected.write_text("unmanaged", encoding="ascii")
    install(setup, root, listening, "--uninstall", expected=3)
    require(unexpected.read_text() == "unmanaged", "Unmanaged content was lost")
    unexpected.unlink()
    install(setup, root, listening)
    require(digest(personal / "connection.json") == identity, "Upgrade changed data")
    if previous:
        require(digest(exe) != original, "Upgrade did not replace the desktop program")
        require(digest(settings) == old_profile[1], "Installer changed the encrypted profile")
    with test_model(app, pg_port, old_profile):
        with serve(root):
            active = int((personal / "data/postmaster.pid").read_bytes().splitlines()[3])
            require(active != pg_port, "Managed cluster did not use a temporary port")
            check_browser("upgrade")
            session = api(ui, "auth/login", data=account)
            token = session["token"]
            require(api(ui, "conversations", token)[0]["id"] == chat_id, "Upgrade lost history")
            choices = api(ui, "workspace/models", token)["models"]
            model = next(item for item in choices if item["name"] == "OfflineFixture")
            require(model["provider"] == "loopback", "Unexpected model provider")
            answer = api(ui, "conversations/chat/stream", token, {
                "message": "请问候", "workspace": {"model_ids": [model["id"]], "tools_enabled": False},
            }, stream=True)
            require("Local-Cedar-291" in answer and "event: done" in answer, "Loopback answer missing")
            test_services(ui, token)
            pending = await_tool(ui, token)
        require(inactive(active), "Temporary database listener survived shutdown")
        with serve(root):
            active = int((personal / "data/postmaster.pid").read_bytes().splitlines()[3])
            other = api(api_port, "auth/login", data=account)
            resume_tool(api_port, other["token"], pending)
    if previous:
        print("PASS previous release profile reused without changes, login, messages and all service routes.")
    require(inactive(active), "Temporary database listener survived shutdown")
    require(digest(personal / "connection.json") == identity, "Temporary port changed saved credentials")
    install(setup, root, listening, "--uninstall")
    require(not app.exists() and digest(personal / "connection.json") == identity, "Uninstall state")
    install(setup, root, listening)
    with serve(root):
        restored = int((personal / "data/postmaster.pid").read_bytes().splitlines()[3])
        require(restored == pg_port, "Preferred port was not reused")
        check_browser("restored")
        login = api(ui, "auth/login", data=account)
        choices = api(ui, "workspace/models", login["token"])["models"]
        require([m["id"] for m in choices] == ["local"], "Model reset or clean environment failed")
        messages = api(ui, f"conversations/{chat_id}/messages", login["token"])
        require(len(messages) >= 2 and messages[-1]["role"] == "assistant", "Reinstall lost answers")
    install(setup, root, listening, "--uninstall", hold_executable=True)
    require(all(inactive(p) for p in (*listening, pg_port)), "Uninstall left a listener")
    print("New install, isolated auth, MCP, chat, port fallback, corruption, upgrade, uninstall and restore passed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--setup", type=Path, default=ROOT / ".local/releases/AgentDemo-Setup.exe")
    parser.add_argument("--browser", action="store_true", help="Check offline onboarding with Chrome")
    parser.add_argument("--previous-root", type=Path,
                        help="Upgrade a test instance of a trusted previous checkout with its installer and checks")
    args = parser.parse_args()
    setup = args.setup.resolve()
    require(digest(setup) == setup.with_suffix(".exe.sha256").read_text().split()[0], "SHA-256 mismatch")
    local = cache_dir("installer")
    local.mkdir(parents=True, exist_ok=True)
    case = local / ("qa-release-" + secrets.token_hex(8))
    case.mkdir()
    test_install(setup, case, browser=args.browser,
                 previous=args.previous_root.resolve() if args.previous_root else None)
    if case.resolve().parent != local or not case.name.startswith("qa-release-"):
        raise RuntimeError("Unexpected check directory")
    shutil.rmtree(case)


if __name__ == "__main__":
    main()
