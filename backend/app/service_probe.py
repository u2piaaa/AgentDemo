"""Explicit, one-shot diagnostics for a single API using the production adapters.

A native dialog sends only one draft over stdin. No web handler, workspace
database, user context, .env inheritance in pipe mode or arbitrary test prompt.
"""

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path

import httpx

from app.core.config import Settings
from app.core.outbound import credential_headers, request_url
from app.services.model_gateway import ModelGateway, ModelResponseError
from app.services.retrieval_reranker import RetrievalReranker

ROLES = ("primary", "secondary", "local", "embedding", "rerank", "search", "custom", "remote")
LIMIT = 128 * 1024


def _draft(raw: bytes, role: str) -> Settings:
    if not 0 < len(raw) <= LIMIT:
        raise ValueError()
    data = json.loads(raw.decode("utf-8-sig"))
    prefixes = {
        "primary": "llm_", "secondary": "secondary_llm_", "local": "local_llm_",
        "embedding": "embedding_", "rerank": "rag_rerank_", "search": "web_search_",
        "custom": "llm_", "remote": "desktop_mcp_services",
    }
    if not isinstance(data, dict):
        raise ValueError()
    options = {}
    for field, value in data.items():
        name = field.lower()
        if name not in Settings.model_fields or not name.startswith(prefixes[role]):
            raise ValueError()
        if name.endswith(("_options", "_models", "_services")):
            value = json.loads(value)
        options[name] = value
    return Settings(_env_file=None, **options)


async def _discover(cfg: Settings, *, embedding: bool = False) -> list[str]:
    service = cfg.embedding if embedding else cfg.primary
    options = cfg.llm_options
    if (cfg.embedding_endpoint_mode if embedding else options.endpoint_mode) != "base":
        raise ValueError()
    messages = not embedding and options.protocol == "messages"
    headers = credential_headers(
        service.key, cfg.embedding_auth if embedding else options.auth,
        default="x-api-key" if messages else "bearer",
    )
    if messages:
        headers["anthropic-version"] = options.anthropic_version
    url = request_url(service.url, "base", "models")
    async with httpx.AsyncClient(timeout=12, trust_env=not service.loopback, follow_redirects=False) as client:
        async with client.stream("GET", url, headers=headers) as response:
            response.raise_for_status()
            data = bytearray()
            async for block in response.aiter_bytes():
                if len(data) + len(block) > 1024 * 1024:
                    raise ModelResponseError("Model catalog too large")
                data.extend(block)
    payload = json.loads(data)
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list) or payload.get("error"):
        raise ModelResponseError("Invalid catalog")
    models = []
    for item in payload["data"]:
        if not isinstance(item, dict):
            continue
        name = item.get("id")
        if (isinstance(name, str) and re.fullmatch(r"[\w.][\w.:/@+~-]{0,119}", name)
                and (not service.key or service.key not in name) and name not in models):
            models.append(name)
            if len(models) == 200:
                break
    return models


async def _test_search(cfg: Settings) -> str:
    from app.services.plugin_registry import PluginRegistry
    from app.services.tool_executor import ToolExecutor
    from app.services.web_search import get_search_provider, search_web

    if get_search_provider(cfg).problem:
        return "config"
    # A fixed sample still uses the packaged tool's schema, timeout and output policy.
    registry = PluginRegistry(Path(__file__).resolve().parents[2] / "plugins")
    registry.load()
    tool = registry.get("web_search")
    if not tool:
        return "config"
    tool.handler = lambda **values: search_web(settings=cfg, **values)
    executor = ToolExecutor()
    executor.settings = cfg
    result = await executor.run(tool, {"query": "AgentDemo", "max_results": 1}, confirmed=True)
    if result.status == "success":
        return "ok"
    code = re.search(r"\bHTTP (\d{3})\b", result.error or "")
    return "http-" + code[1] if code else "format"


async def check(settings: Settings, role: str, discover: bool = False, profile: str = "") -> dict:
    """Return only safe status codes and, when requested, public model IDs."""
    cfg = settings.model_copy(update={"llm_max_retries": 0, "llm_request_timeout_seconds": 15})
    try:
        async with asyncio.timeout(18):
            if role == "remote":
                from app.mcp.client import McpClientManager
                from app.mcp.config import McpConfig, McpServerConfig
                from app.core.outbound import valid_endpoint

                if discover or len(cfg.desktop_mcp_services) != 1:
                    return {"code": "config"}
                item = cfg.desktop_mcp_services[0]
                if not valid_endpoint(item.url):
                    return {"code": "config"}
                server = McpServerConfig(name=item.name, transport="streamable-http", url=item.url)
                server._session_headers = credential_headers(item.api_key, item.auth)
                client = McpClientManager(McpConfig(servers=[server]))
                await client.list_tools(item.name)
                return {"code": "ok"}
            if role == "search":
                return {"code": "config" if discover else await _test_search(cfg)}
            if role == "rerank":
                if not cfg.reranker.enabled or discover:
                    return {"code": "config"}
                async with httpx.AsyncClient(
                    timeout=10, follow_redirects=False, trust_env=not cfg.reranker.loopback,
                ) as client:
                    await RetrievalReranker(cfg).request(client, "blue", ["blue", "red"])
                return {"code": "ok"}
            if role == "embedding":
                if not cfg.embedding.enabled:
                    return {"code": "config"}
                if not discover:
                    await ModelGateway(cfg).embed_texts(["AgentDemo"])
                    return {"code": "ok"}
            else:
                from app.services.workspace_turn import targets
                group = f"custom:{profile}" if profile else role
                route = next((r for r in targets(cfg).values() if r.group == group), None)
                if not route or route.key == "local":
                    return {"code": "config"}
                cfg = route.settings
                if not discover:
                    has_text, total = False, 0
                    messages = [{"role": "user", "content": "Reply OK."}]
                    async for part in ModelGateway(cfg).stream_messages(route.name, messages):
                        total += len(part)
                        if total > LIMIT:
                            return {"code": "format"}
                        has_text |= bool(part.strip())
                    return {"code": "ok" if has_text else "format"}
            models = await _discover(cfg, embedding=role == "embedding")
            return {"code": "ok" if models else "empty", "models": models}
    except httpx.HTTPStatusError as exc:
        return {"code": f"http-{exc.response.status_code}"}
    except (httpx.TimeoutException, TimeoutError):
        return {"code": "timeout"}
    except (httpx.TransportError, OSError):
        return {"code": "network"}
    except Exception:
        return {"code": "format"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=ROLES)
    parser.add_argument("--profile", help="Configured ID for the custom role")
    parser.add_argument("--models", action="store_true", help="List available models instead")
    parser.add_argument("--pipe", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    result = {"code": "config"}
    try:
        role = args.role
        if args.pipe:
            Settings.model_config["env_file"] = None
            settings = _draft(sys.stdin.buffer.read(LIMIT + 1), role)
            if role == "custom":
                role = "primary"
        else:
            settings = Settings()
        result = asyncio.run(check(settings, role, args.models, args.profile or ""))
    except Exception:
        pass  # Neither tracebacks nor untrusted provider text belong in the dialog.
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result["code"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
