"""Read-only, schema-checked shortcuts for explicitly addressed Hub resources."""

from dataclasses import dataclass
import re
from urllib.parse import unquote, urlsplit

from fastapi import HTTPException

from app.agent.constants import MCP_GITHUB_SERVER_NAME, MCP_HUGGINGFACE_SERVER_NAME
from app.core.public_web import public_link
from app.schemas import AgentToolPlan
from app.services.plugin_registry import TOOL_PROVIDER_MCP_SERVER, RegisteredTool
from app.services.tool_schema import validate_tool_schema

_HF = re.compile(r"(?<![\w.])hugging\s*face\b|抱抱脸", re.I | re.ASCII)
_GITHUB = {"github.com", "www.github.com"}
_HUB = {"huggingface.co", "hf.co", "www.huggingface.co"}
_SEGMENT = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,119}")
_REPO = re.compile(r"(?<![\w./-])([a-zA-Z0-9_][\w.-]{0,95}/[a-zA-Z0-9_][\w.-]{0,95})(?![\w./-])", re.ASCII)
_RESERVED = {
    "blog", "settings", "login", "models", "organizations", "orgs", "join", "api", "users",
    "collections", "posts", "chat", "pricing", "jobs", "learn", "enterprise", "tasks", "oauth",
}
_HF_SEARCH = {
    "model": ("model_search", "hub_repo_search", "repo_search"),
    "dataset": ("dataset_search", "hub_repo_search", "repo_search"),
    "space": ("space_search", "spaces_semantic_search", "hub_repo_search", "repo_search"),
    "paper": ("paper_search", "papers_semantic_search"),
    "docs": ("hf_doc_search", "doc_search"),
}


@dataclass(frozen=True)
class HubRequest:
    server: str
    ids: tuple[str, ...] = ()
    params: tuple[tuple[tuple[str, ...], object], ...] = ()
    optional: tuple[tuple[str, object], ...] = ()
    url: str = ""

    def arguments(self, tool: RegisteredTool) -> dict | None:
        schema = tool.manifest.parameters
        properties = schema.get("properties") or {}
        required = schema.get("required") or []
        if not isinstance(properties, dict) or not isinstance(required, list):
            return None
        args = {}
        for keys, value in self.params:
            # Never silently drop a target, number or revision to fit an older tool.
            key = next((k for k in keys if k in properties or k in required), None)
            if key is None:
                if properties:
                    if "url" in properties and self.url:
                        args["url"] = self.url
                        continue
                    return None
                key = keys[0]
            args[key] = [value] if key in {"repo_ids", "repo_types"} else value
        for key, value in self.optional:
            if key in properties or key in required:
                args[key] = value
        if self.url and "url" in required:
            args["url"] = self.url
        try:
            validate_tool_schema(schema, args, label="Hub arguments")
        except HTTPException:
            return None
        return args

    def plan(self, tools: list[RegisteredTool]) -> AgentToolPlan:
        label = "GitHub" if self.server == MCP_GITHUB_SERVER_NAME else "Hugging Face"
        if not self.ids:
            return AgentToolPlan(
                reason=f"暂时无法识别这个 {label} 页面。请提供具体的仓库或支持的资源地址。",
                stop_code="invalid_target",
            )
        available = {
            tool.provider_tool_id: tool for tool in tools
            if tool.manifest.enabled and tool.provider == TOOL_PROVIDER_MCP_SERVER
            and tool.server_name == self.server
        }
        for name in self.ids:
            tool = available.get(name)
            if not tool or (args := self.arguments(tool)) is None:
                continue
            return AgentToolPlan(
                no_tool=False, tool_name=tool.manifest.name, provider=tool.provider,
                server_name=self.server, provider_tool_id=name, arguments=args,
                reason=f"使用 {label} 的只读工具查阅你指定的内容。",
                requires_confirmation=tool.manifest.requires_confirmation,
            )
        return AgentToolPlan(
            reason=f"没有可用的 {label} 只读工具匹配这项请求。请在运行详情检查 MCP 连接和 {self.ids[0]} 的参数。",
            stop_code="unavailable",
        )


def _parts(url: str) -> list[str]:
    parts = [unquote(part) for part in urlsplit(url).path.strip("/").split("/")]
    if any(part in {"", ".", ".."} or re.search(r"[/\\\x00-\x1f\x7f]", part) for part in parts):
        return []
    return parts


def _github(url: str, parts: list[str], path: str | None) -> HubRequest:
    server = MCP_GITHUB_SERVER_NAME
    if len(parts) < 2:
        return HubRequest(server)
    owner, repo, *rest = parts
    repo = repo.removesuffix(".git")
    if (not _SEGMENT.fullmatch(owner) or not _SEGMENT.fullmatch(repo)
            or owner.casefold() in {"orgs", "settings", "features", "topics", "marketplace", "login"}):
        return HubRequest(server)
    base = ((("owner",), owner), (("repo",), repo))
    if rest and rest[0] in {"issues", "pull"}:
        if len(rest) < 2 or not re.fullmatch(r"[1-9][0-9]{0,11}", rest[1]):
            return HubRequest(server)
        issue = rest[0] == "issues"
        name, number = ("issue_read", "issue_number") if issue else ("pull_request_read", "pullNumber")
        method = "get"
        if len(rest) > 2:
            if issue or rest[2:] not in (["files"], ["commits"]):
                return HubRequest(server)
            method = "get_" + rest[2]
        return HubRequest(server, (name,), base + ((("method",), method), ((number,), int(rest[1]))))
    if len(rest) == 2 and rest[0] == "commit" and re.fullmatch(r"[\da-fA-F]{7,64}", rest[1]):
        return HubRequest(server, ("get_commit",), base + ((("sha",), rest[1]),))
    if rest:
        if (len(rest) < 2 or rest[0] not in {"tree", "blob"}
                or (rest[0] == "blob" and len(rest) < 3)):
            return HubRequest(server)
        path = "/".join(rest[2:]) or path
        base += ((("ref", "sha", "branch"), rest[1]),)
    path = (path or "").replace("\\", "/")
    if path.startswith("/") or ".." in path.split("/") or ":" in path:
        return HubRequest(server)
    return HubRequest(server, ("get_file_contents",), base + ((("path",), path),), url=url)


def _hf_query(message: str) -> str:
    text = " ".join(message.split())
    text = re.split(r"\s+(?:and\s+)?summari[sz]e\b|并总结", text, maxsplit=1, flags=re.I)[0]
    text = re.sub(
        r"^(?:please\s+)?(?:search|find|look\s+up|show)\s+(?:on\s+)?hugging\s*face\s+"
        r"(?:hub\s+)?(?:models?|datasets?|spaces?|papers?|docs?|documentation)?\s*(?:for\b|about\b)?\s*",
        "", text, flags=re.I,
    )
    text = re.sub(r"^(?:请)?(?:在\s*)?(?:(?:hugging\s*face|抱抱脸)\s*上?)?\s*"
                  r"(?:搜索|查一下|找一下|查找|查|找)\s*", "", text, flags=re.I)
    return text.strip(" .,。，") or message.strip()


def _hf_kind(text: str) -> str:
    for kind, terms in (
        ("dataset", r"\bdatasets?\b|数据集"), ("space", r"\bspaces?\b"),
        ("paper", r"\bpapers?\b|论文"), ("docs", r"\b(?:docs?|documentation)\b|文档"),
        ("model", r"\b(?:models?|qwen\w*|quant\w*)\b|模型|量化"),
    ):
        if re.search(terms, text, re.I | re.ASCII):
            return kind
    return ""


def _hf(message: str, url: str, parts: list[str]) -> HubRequest | None:
    server = MCP_HUGGINGFACE_SERVER_NAME
    repo = ""
    kind = _hf_kind(message)
    if url:
        if not parts or parts[0] in _RESERVED:
            return HubRequest(server)
        if parts[0] == "docs" and len(parts) > 1:
            return HubRequest(server, ("hf_doc_fetch",), ((("doc_url", "url"), url),))
        if parts[0] == "papers":
            if len(parts) != 2 or not re.fullmatch(r"\d{4}\.\d{4,5}(?:v\d+)?", parts[1]):
                return HubRequest(server)
            return HubRequest(server, _HF_SEARCH["paper"], ((("query", "q"), parts[1]),))
        kind = "model"
        if parts[0] in {"datasets", "spaces"}:
            kind = parts.pop(0)[:-1]
        if len(parts) < 2 or not all(map(_SEGMENT.fullmatch, parts[:2])):
            return HubRequest(server)
        repo = "/".join(parts[:2])
    elif match := _REPO.search(message):
        repo = match.group(1).rstrip(".")
    if repo:
        options = ()
        if kind in {"model", "space", "dataset"}:
            options = (("repo_type", kind), ("type", kind))
        if "readme" in message.casefold():
            options += (("include_readme", True),)
        return HubRequest(
            server, ("hub_repo_details", "repo_details"),
            ((("repo_ids", "repo_id", "repository", "id"), repo),), options, url,
        )
    if not kind:
        return None
    options = (("repo_types", [kind]),) if kind in {"model", "space", "dataset"} else ()
    query = _hf_query(message)
    return HubRequest(server, _HF_SEARCH[kind], ((("query", "q", "search", "text", "prompt"), query),), options)


def hub_request(message: str, url: str | None, path: str | None = None) -> HubRequest | None:
    if url:
        link = public_link(url)
        if not link:
            return None
        if link.host in _GITHUB:
            return _github(url, _parts(url), path)
        if link.host in _HUB:
            return _hf(message, url, _parts(url))
    elif _HF.search(message):
        return _hf(message, "", [])
    return None
