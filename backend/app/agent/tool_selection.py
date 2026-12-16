"""Shortlist tools locally so a model never needs the entire service catalog."""

from dataclasses import dataclass
from hashlib import sha256
import json
import re

from app.agent.constants import MCP_FETCH_TOOL_NAME, WEB_SEARCH_TOOL_NAME
from app.services.plugin_registry import RegisteredTool
from app.services.tool_protocols import Function


_HINTS = {
    "search_files": "本机 项目 搜索 文件 代码 查找 find file repository",
    "list_dir": "本机 项目 目录 文件夹 结构 列出 folder directory",
    "read_file": "本机 项目 读取 文件 内容 文档 read file",
    "web_search": "联网 公开 搜索 新闻 最新 来源 资料 来源 online news web search sources",
    "mcp.fetch.fetch": "网页 链接 原文 读取 网址 打开 fetch url webpage",
}
_TOKENS = re.compile(r"[a-z0-9]{2,}|[\u3400-\u9fff]+")
_URL = re.compile(r"https?://[^\s<>\x22]+")
_MAX_DEFINITION = 6500


@dataclass(frozen=True)
class Offer:
    function: Function
    tool: RegisteredTool


def terms(text: str) -> set[str]:
    tokens = set()
    for token in _TOKENS.findall(text.casefold()):
        if token.isascii() or len(token) < 3:
            tokens.add(token)
        else:
            tokens.update(token[i:i+2] for i in range(len(token) - 1))
    return tokens


def alias(name: str) -> str:
    # Preserve short native names. MCP names can contain dots which several
    # providers reject. The digest disambiguates normalized or truncated names.
    if re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,63}", name):
        return name
    stem = re.sub("[^a-zA-Z0-9_-]", "_", name)[:49]
    return "t_" + stem + "_" + sha256(name.encode()).hexdigest()[:12]


def _schema(value, depth=0, properties=False):
    if depth > 12:
        raise ValueError("Tool schema nested too deeply")
    if isinstance(value, dict):
        clean = {}
        for key, item in value.items():
            if not properties:
                if key in {"examples", "example", "default", "title", "$comment", "$schema"}:
                    continue
                if key == "description":
                    item = str(item)[:200]
                if key in {"$ref", "$dynamicRef"} and not str(item).startswith("#"):
                    raise ValueError("External schema reference")
                if key == "format" and item == "path":
                    continue
            clean[key] = _schema(item, depth + 1, not properties and key in {
                "properties", "patternProperties", "definitions", "$defs",
            })
        return clean
    if isinstance(value, list):
        return [_schema(item, depth + 1) for item in value]
    return value


def shortlist(tools: list[RegisteredTool], prompt: str, *, limit: int, budget: int,
              allow_search: bool, allow_fetch: bool) -> list[Offer]:
    words = terms(prompt[:4096])
    lower = prompt.casefold()
    ranked = []
    for tool in tools:
        manifest = tool.manifest
        name = manifest.name
        if not manifest.enabled or name.startswith("mcp_ref."):
            continue
        if name == WEB_SEARCH_TOOL_NAME and not allow_search:
            continue
        if name == MCP_FETCH_TOOL_NAME and not allow_fetch:
            continue
        ids = terms(name)
        score = 8 * len(words & ids)
        score += 3 * len(words & terms(_HINTS.get(name, "")))
        score += len(words & terms(manifest.description[:300]))
        if name.casefold() in lower:
            score += 1000
        elif tool.server_name and tool.server_name.casefold() in lower:
            score += 20
        ranked.append((-score, name, tool))
    offered: list[Offer] = []
    names = set()
    for _, name, tool in sorted(ranked, key=lambda item: (item[0], item[1])):
        if len(offered) >= limit or budget < 100:
            break
        key = alias(name)
        if key in names:
            continue
        try:
            source = tool.manifest.parameters
            if source.get("type", "object") != "object":
                continue
            if len(json.dumps(source, ensure_ascii=False)) > _MAX_DEFINITION * 2:
                continue
            schema = _schema(source)
            schema.setdefault("type", "object")
            schema.setdefault("properties", {})
            description = " ".join(tool.manifest.description.split())[:260]
            size = len(key) + len(description) + len(json.dumps(schema, ensure_ascii=False)) + 96
        except (RecursionError, ValueError, TypeError):
            continue
        if size > min(budget, _MAX_DEFINITION):
            continue
        budget -= size
        names.add(key)
        offered.append(Offer(Function(key, description, schema), tool))
    return offered


def explicitly_named(prompt: str, tools: list[RegisteredTool]) -> RegisteredTool | None:
    """Only unambiguous, complete identifiers qualify for the direct MCP shortcut."""
    lower = prompt.casefold()
    matches = []
    for tool in tools:
        if not tool.manifest.enabled:
            continue
        name = tool.manifest.name.casefold()
        if name in lower and re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w.-])", lower):
            return tool
        part = (tool.provider_tool_id or "").casefold()
        if not part or part not in lower:
            continue
        if re.search(rf"(?<![\w.-]){re.escape(part)}(?![\w.-])", lower) and (
            (tool.server_name or "").casefold() in lower
            or re.search(r"\b(?:call|invoke|use|run)\b|调用|使用|运行", lower)
        ):
            matches.append(tool)
    return matches[0] if len(matches) == 1 else None


def mentioned_urls(prompt: str) -> set[str]:
    return {url.rstrip(".,!?;。！？，；）)'") for url in _URL.findall(prompt)}
