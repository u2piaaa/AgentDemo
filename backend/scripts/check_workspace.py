"""Run Chrome against a real built workspace and a disposable PostgreSQL database.

Requires a loopback TEST_DATABASE_URL for a test database with CREATEDB, the
locked backend environment, the built frontend, Node 24 and a Chrome install.
There is no dependency on real user data, model credentials or external URLs.
"""

import argparse
import asyncio
from contextlib import asynccontextmanager, chdir, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import sys
import tempfile
import threading
import uuid

from alembic import command
from alembic.config import Config
import asyncpg
from sqlalchemy.engine import make_url
import uvicorn

BACKEND = Path(__file__).resolve().parents[1]
WEB = BACKEND.parent / "frontend"
CODES = ("Rain-291", "Cloud-882", "Amber-871", "Fixture-057")


def browser_config(app, **options):
    # Config's default dictConfig removes our uvicorn.error handler, including
    # when a second test server is constructed while the first one is running.
    return uvicorn.Config(
        app,
        log_config=None,
        log_level="warning",
        access_log=False,
        proxy_headers=False,
        timeout_graceful_shutdown=5,
        **options,
    )


@contextmanager
def check_background_errors():
    """Fail the browser run if the service or an event-loop callback fails."""
    loop = asyncio.get_running_loop()
    previous = loop.get_exception_handler()
    callbacks = 0

    def report(current, context):
        nonlocal callbacks
        callbacks += 1
        if previous is None:
            current.default_exception_handler(context)
        else:
            previous(current, context)

    logger = logging.getLogger("uvicorn.error")
    report_to_stderr = not logger.hasHandlers()

    class ServerErrors(logging.StreamHandler):
        count = 0

        def emit(self, record):
            self.count += 1
            if report_to_stderr:
                super().emit(record)

    errors = ServerErrors()
    errors.setLevel(logging.ERROR)
    logger.addHandler(errors)
    loop.set_exception_handler(report)
    try:
        yield
    finally:
        loop.set_exception_handler(previous)
        logger.removeHandler(errors)
        errors.close()
    if callbacks or errors.count:
        raise RuntimeError(
            f"Browser service reported {callbacks} event loop error(s) and {errors.count} server error(s)"
        )


@asynccontextmanager
async def scratch_database():
    raw_url = os.environ.get("TEST_DATABASE_URL", "")
    if not raw_url:
        raise SystemExit("Set a local TEST_DATABASE_URL with CREATEDB first.")
    url = make_url(raw_url)
    if (
        url.get_backend_name() != "postgresql"
        or url.host not in {"127.0.0.1", "localhost", "::1"}
        or "test" not in (url.database or "").lower()
        or url.query
    ):
        raise SystemExit("A loopback PostgreSQL test database without query overrides is required.")
    admin = await asyncpg.connect(
        url.set(drivername="postgresql").render_as_string(hide_password=False)
    )
    name = f"agentdemo_smoke_{uuid.uuid4().hex}"
    try:
        await admin.execute(f'CREATE DATABASE "{name}"')
        try:
            yield url.set(drivername="postgresql+asyncpg", database=name).render_as_string(
                hide_password=False
            )
        finally:
            # Only the database created by this invocation. No FORCE or termination of clients.
            await admin.execute(f'DROP DATABASE "{name}"')
    finally:
        await admin.close()


@contextmanager
def fixture_model(root: Path):
    lock = threading.Lock()

    class Model(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/v1/search":
                assert "星云" in body["query"] and body["max_results"] == 5
                assert body["recency_days"] == 7
                with lock, (root / "searched.txt").open("a", encoding="utf-8") as log:
                    log.write("query\n")
                rows = [
                    {"title": "星云系统 2.0 发布说明", "url": "https://docs.example.org/Release",
                     "published_at": "2026-12-16", "snippet": "星云系统 2.0 新增离线阅读。"},
                    {"title": "重复索引", "url": "https://docs.example.org/Release?utm_source=foo"},
                    {"title": "星云系统 2.0 迁移指南", "url": "https://docs.example.org/Migrate",
                     "snippet": "迁移前可以导出现有的阅读列表。"},
                    {"title": "阅读器适配进展", "url": "https://news.example.net/almanac",
                     "snippet": "第三方阅读器将在下一版支持新格式。"},
                    {"title": "隐藏的结果", "url": "https://blocked.example.org/other"},
                ]
                if "空白页" in body["query"]:
                    rows = [{**rows[0], "url": "https://docs.example.org/Empty"}]
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"results": rows}).encode())
                return
            assert self.path == "/v1/chat/completions"
            messages = body["messages"]
            material = "\n".join(message["content"] for message in messages)
            if body.get("tools"):
                assert body["stream"] is False and body["parallel_tool_calls"] is False
                prompt = json.loads(messages[-1]["content"])
                actions = prompt["actions"]
                assert "参会" in prompt["request"]
                fn = next(t["function"] for t in body["tools"] if "check_meeting" in t["function"]["name"])
                message = {"role": "assistant", "content": "仅用于工具规划，不应显示在回复中。"}
                choice = {"message": message, "finish_reason": "stop"}
                if len(actions) < 2:
                    args = {"field": "room"}
                    if actions:
                        assert "青云厅" in actions[-1]["evidence"]
                        args = {"field": "people", "room": "青云厅"}
                    message["tool_calls"] = [{
                        "id": "step", "type": "function",
                        "function": {"name": fn["name"], "arguments": json.dumps(args)},
                    }]
                    choice["finish_reason"] = "tool_calls"
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"choices": [choice]}).encode())
                return
            markers = [code for code in CODES if code in material]
            record = {"model": body["model"], "markers": markers, "count": len(messages)}
            with lock, (root / "calls.jsonl").open("a", encoding="utf-8") as log:
                log.write(json.dumps(record) + "\n")
            answer = " ".join(f"**{code}** [1]" for code in markers) or "本轮没有项目资料。"
            if "星云系统 2.0 发布说明" in material:
                answer = "星云系统 2.0 新增了离线阅读。[W1] 迁移前可导出阅读列表。[W2]"
                if "离线缓存最长 30 天" in material:
                    answer += " 发布说明中标注的离线缓存时长为 **30 天**。[W1]"
            if "青云厅" in material and "16 位参会者" in material:
                answer = "会议地点为**青云厅**，已有 **16 人**登记参会。"
            if "协议测试" in material:
                answer = (
                    '<｜DSML｜tool_calls><｜DSML｜invoke name="invalid"></｜DSML｜invoke>'
                    "</｜DSML｜tool_calls>" + answer
                )
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for start in range(0, len(answer), 4):
                chunk = {"choices": [{"delta": {"content": answer[start : start + 4]}}]}
                self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")

    with ThreadingHTTPServer(("127.0.0.1", 0), Model) as httpd:
        worker = threading.Thread(target=httpd.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{httpd.server_port}/v1"
        finally:
            httpd.shutdown()
            worker.join()


def prepare(root: Path, db_url: str, model: str) -> dict[str, str]:
    # Only keep the settings required to run Python, Node and Chrome.
    keep = {
        "PATH",
        "LANG",
        "LC_ALL",
        "HOME",
        "SYSTEMROOT",
        "TEMP",
        "TMP",
        "TMPDIR",
        "USERPROFILE",
        "LOCALAPPDATA",
        "APPDATA",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "PROGRAMW6432",
        "PATHEXT",
        "COMSPEC",
        "CHROME_PATH",
        "AGENTDEMO_QA_REPORT_DIR",
        "XDG_RUNTIME_DIR",
        "CI",
    }
    system = {key: value for key, value in os.environ.items() if key.upper() in keep}
    server = {
        "transport": "stdio",
        "protocol_mode": "legacy",
        "resources": [{"name": "交接说明", "uri": "memo://project/handoff", "text": "资料正文"}],
        "prompts": [{"name": "review", "messages": [{"content": "只列出待确认的事项"}]}],
        "command": sys.executable,
        "args": ["-B", str(BACKEND / "scripts" / "browser_fetch.py"), str(root / "fetch.txt")],
    }
    config = root / "servers.json"
    config.write_text(json.dumps({"servers": {"fetch": server}}), encoding="utf-8")
    plugin = root / "plugins" / "web_search"
    plugin.mkdir(parents=True)
    for name in ("manifest.json", "tool.py"):
        (plugin / name).write_bytes((BACKEND.parent / "plugins" / "web_search" / name).read_bytes())
    os.environ.clear()
    os.environ.update(
        system,
        DATABASE_URL=db_url,
        PYTHONUTF8="1",
        PLUGIN_DIR=str(root / "plugins"),
        WEB_SEARCH_PROVIDER="http-json",
        WEB_SEARCH_BASE_URL=model + "/search",
        WEB_SEARCH_BLOCK_DOMAINS="blocked.example.org",
        WEB_SEARCH_REQUIRE_CONFIRMATION="true",
        MCP_CONFIG_PATH=str(config),
        LLM_PROVIDER="fixture",
        LLM_BASE_URL=model,
        LLM_CHAT_MODEL="Orchid",
        LLM_EXTRA_MODELS='["Cedar"]',
        LLM_MAX_RETRIES="0",
        LLM_API_KEY_REQUIRED="false",
    )
    return system


async def smoke(root: Path, browser_env: dict[str, str], encoder: Path | None = None):
    if encoder:
        # Explicit opt-in, never hand a local model path or user settings to Chrome.
        os.environ["AGENTDEMO_LOCAL_MODEL_DIR"] = str(encoder)
        from app.services import local_encoder

        if not await local_encoder.one("本机检索验收"):
            raise RuntimeError("Could not verify and run the requested local encoder")
        browser_env["AGENTDEMO_QA_ENCODER"] = "1"
    from app.core.loopback import browser_listener
    from app.db.database import engine
    from app.local_server import create_local_app

    config = Config()
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    await asyncio.to_thread(command.upgrade, config, "head")
    server = uvicorn.Server(browser_config(create_local_app()))
    with check_background_errors(), browser_listener() as sockets:
        origin = f"http://127.0.0.1:{sockets[0].getsockname()[1]}/"
        task = asyncio.create_task(server.serve(sockets=sockets))
        try:
            async with asyncio.timeout(45):
                while not server.started:
                    if task.done():
                        await task
                        raise RuntimeError("Workspace did not start")
                    await asyncio.sleep(0.05)
            browser = await asyncio.create_subprocess_exec(
                "node",
                str(WEB / "qa" / "workspace.mjs"),
                origin,
                str(root),
                env=browser_env,
            )
            try:
                async with asyncio.timeout(360 if "AGENTDEMO_QA_REAL_PLANNER" in browser_env else 180):
                    if await browser.wait():
                        raise SystemExit("Workspace browser checks failed")
            finally:
                if browser.returncode is None:
                    browser.terminate()
                    await browser.wait()
        finally:
            server.should_exit = True
            try:
                await task
            finally:
                await engine.dispose()
                await asyncio.sleep(0)  # Drain final transport callbacks before declaring a pass.


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-port", type=int, help="Opt in to a loopback Chat Completions test")
    parser.add_argument("--model-id", help="Local test model name (no credentials)")
    parser.add_argument("--encoder-dir", type=Path, help="Require the bundled, hash-checked BGE directory")
    args = parser.parse_args()
    encoder = args.encoder_dir.resolve() if args.encoder_dir else None
    if args.model_port is not None or args.model_id is not None:
        if not (args.model_id and args.model_port and 1024 <= args.model_port <= 65535):
            parser.error("Provide a model ID and a local port from 1024 to 65535.")
    if not (WEB / "dist" / "index.html").is_file():
        raise SystemExit("Build the frontend with npm ci and npm run build first.")
    sys.path.insert(0, str(BACKEND))
    sys.path.insert(1, str(BACKEND.parent))
    from desktop.cache_paths import cache_dir

    temporary = cache_dir("browser")
    temporary.mkdir(parents=True, exist_ok=True)
    async with scratch_database() as db_url:
        with tempfile.TemporaryDirectory(dir=temporary, prefix="agentdemo-smoke-") as directory:
            root = Path(directory).resolve()
            with chdir(root):
                if args.model_port:
                    url = f"http://127.0.0.1:{args.model_port}/v1"
                    browser_env = prepare(root, db_url, url)
                    os.environ.update(
                        LLM_CHAT_MODEL=args.model_id, LLM_PROVIDER="local-test",
                        LLM_EXTRA_MODELS="[]", AGENT_PLANNER_TIMEOUT_SECONDS="60",
                        LLM_OPTIONS='{"temperature":0,"max_output_tokens":512}',
                        WEB_SEARCH_PROVIDER="disabled", WEB_SEARCH_BASE_URL="",
                    )
                    await smoke(root, {**browser_env, "AGENTDEMO_QA_REAL_PLANNER": "1"}, encoder)
                else:
                    with fixture_model(root) as model:
                        await smoke(root, prepare(root, db_url, model), encoder)


if __name__ == "__main__":
    asyncio.run(main())
