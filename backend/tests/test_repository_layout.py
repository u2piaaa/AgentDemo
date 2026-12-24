"""Repository entry points and source installs, with no live config or MCP process."""

import json
import re
from pathlib import Path
from shutil import copyfile
from unittest.mock import patch

import pytest
import yaml

from app.core.config import Settings
from app.mcp.config import active_mcp_config, load_mcp_config

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def docs(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import check_docs

    return check_docs


def test_repository_links_and_anchors(docs):
    errors = docs.check_repository(ROOT)
    assert not errors, "\n".join(errors)


def test_multilingual_readmes_cross_link_consistently():
    readmes = ("README.md", "README.en.md", "README.zh-TW.md", "README.ja.md")
    for name in readmes:
        content = (ROOT / name).read_text(encoding="utf-8")
        assert "AgentDemo" in content
        assert "frontend/public/mark.svg" in content
        for sibling in readmes:
            if sibling != name:
                assert f'href="{sibling}"' in content, f"{name} missing switcher link to {sibling}"


def test_launch_commands_require_real_files_even_if_mentioned_in_code(tmp_path, docs):
    (tmp_path / "README.md").write_text(
        "```powershell\n.\\Start-AgentDemo.ps1 -Check\n```\n", encoding="utf-8"
    )
    (tmp_path / "Start-AgentDemo.ps1").mkdir()  # A directory cannot be executed.
    errors = docs.check_repository(tmp_path)
    for entry in (
        "Start-AgentDemo.ps1",
        "scripts/Start-AgentDemo.ps1",
        "backend/app/local_server.py",
        "backend/scripts/share_visitors.py",
        "backend/scripts/check_connector.py",
        "backend/scripts/check_remote.py",
        "config/README.md",
        "desktop/Build-Windows.ps1",
        "examples/remote/Caddyfile.example",
        "examples/remote/cloudflared.yml.example",
    ):
        assert f"{entry}: missing entry point" in errors


def test_named_tunnel_example_matches_only_visitor_paths():
    from app.remote.gateway import SHAPES

    sample = ROOT / "examples" / "remote" / "cloudflared.yml.example"
    config = yaml.safe_load(sample.read_text(encoding="utf-8"))
    first, fallback = config["ingress"]
    assert fallback == {"service": "http_status:404"}
    assert first["hostname"] == "guest.example.org"
    assert first["service"] == "http://127.0.0.1:17837"
    allow = re.compile(first["path"]).search
    for path in ["/", "/mark.svg", "/assets/guest-X.js", "/assets/guest-X.css"]:
        assert allow(path)
    for action in SHAPES:
        assert allow(f"/visit/{action}")
    for private in ("/api/auth/status", "/api/conversations", "/visit/admin", "/assets/../x.js"):
        assert not allow(private)


def test_local_navigation_skips_code_and_historical_snapshots(tmp_path, docs):
    page = tmp_path / "说明.md"
    page.write_text(
        "# 安装、更新与卸载\n"
        "## Fetch `MCP`\n"
        "## Fetch MCP\n"
        '<a name="legacy"></a>\n'
        "[首节](#安装更新与卸载)\n"
        "`[example](missing.md)`\n"
        "````md\n```\n[example](missing.md)\n````\n"
        "~~~html\n<a href='missing.html'>Example</a>\n~~~\n"
        "[旧版](https://github.com/u2piaaa/AgentDemo/blob/abcdef1/old.md#old)\n",
        encoding="utf-8",
    )
    home = tmp_path / "README.md"
    home.write_text(
        "[`设置`](说明.md#fetch-mcp-1) [旧书签](说明.md#legacy)\n"
        "[中文](%E8%AF%B4%E6%98%8E.md#%E5%AE%89%E8%A3%85更新与卸载)\n"
        "[页面](Index.html#tools)\n",
        encoding="utf-8",
    )
    html = tmp_path / "Index.html"
    html.write_text('<a href="说明.md#fetch-mcp" id="tools">说明</a>', encoding="utf-8")
    assert docs.check_links(tmp_path, [home, page, html]) == []


def test_detects_case_sensitive_paths_stale_headings_and_issue_links(tmp_path, docs):
    page = tmp_path / "Guide.md"
    page.write_text(
        "# Setup\n[错误文件名](guide.md)\n[过期章节](#missing)\n![插图](lost.png)\n"
        "[跨行\n标题](stale.md)\n",
        encoding="utf-8",
    )
    form = tmp_path / "config.yml"
    form.write_text(
        "  url: https://github.com/u2piaaa/AgentDemo/blob/run/moved.md\n", encoding="utf-8"
    )
    errors = "\n".join(docs.check_links(tmp_path, [page, form]))
    assert "Guide.md:2: guide.md" in errors
    assert "Guide.md:3: #missing" in errors
    assert "Guide.md:4: lost.png" in errors
    assert "Guide.md:6: stale.md" in errors
    assert "config.yml:1:" in errors and "moved.md" in errors


@pytest.mark.parametrize(
    ("setting", "command"),
    [
        (None, None),
        ("../config/mcp.servers.json", None),
        ("../config/mcp.servers.json", "../mcp/fetch/.venv/bin/python"),
        ("../mcp.servers.json", "mcp/fetch/.venv/Scripts/python.exe"),
    ],
    ids=["default", "private-copy", "private-posix", "legacy-root"],
)
def test_fetch_command_is_relative_to_selected_json(tmp_path, monkeypatch, setting, command):
    backend = tmp_path / "backend"
    backend.mkdir()
    monkeypatch.chdir(backend)
    example = tmp_path / "config/mcp.servers.example.json"
    example.parent.mkdir()
    copyfile(ROOT / "config/mcp.servers.example.json", example)
    selected = example
    if setting is None:
        copyfile(ROOT / "backend/.env.example", backend / ".env")
        # A private copy only takes effect once its path has been configured.
        copyfile(example, example.with_name("mcp.servers.json"))
    else:
        selected = (backend / setting).resolve()
        if command:
            payload = json.loads(example.read_text(encoding="utf-8"))
            payload["servers"]["fetch"]["command"] = command
            selected.write_text(json.dumps(payload), encoding="utf-8")
        else:
            copyfile(example, selected)
        Path(".env").write_text(f"MCP_CONFIG_PATH={setting}\n", encoding="utf-8")

    with patch.dict("os.environ", clear=True):
        path = Settings(_env_file=Path(".env")).mcp_config_path
    assert path.resolve() == selected
    fetch = next(s for s in load_mcp_config(path).servers if s.name == "fetch")
    executable = "bin/python" if command and command.endswith("/python") else "Scripts/python.exe"
    assert Path(fetch.command) == tmp_path / "mcp/fetch/.venv" / executable


def test_source_checkout_without_optional_mcp_skips_client_config(tmp_path, monkeypatch):
    backend = tmp_path / "backend"
    backend.mkdir()
    monkeypatch.chdir(backend)
    (tmp_path / "config").mkdir()
    private = tmp_path / "config/mcp.servers.json"
    private.write_text("invalid JSON must not be read", encoding="utf-8")
    Path(".env").write_text(
        "MCP_CONFIG_PATH=../config/mcp.servers.json\nMCP_CLIENT_ENABLED=false\n",
        encoding="utf-8",
    )
    with patch.dict("os.environ", clear=True):
        settings = Settings(_env_file=Path(".env"))
    assert settings.mcp_config_path.resolve() == private
    assert not settings.mcp_client_active
    assert active_mcp_config(settings).servers == []


def test_default_checks_do_not_read_private_services_from_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        "WEB_SEARCH_PROVIDER=mock\nLLM_API_KEY=fixture-value\n", encoding="utf-8"
    )
    assert Settings().web_search_provider == "disabled"
    assert not Settings().llm_api_key
    assert Settings(_env_file=tmp_path / ".env").web_search_provider == "mock"
