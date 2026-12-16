"""Private, deterministic identity of the action shown for approval."""

from hashlib import sha256
import json

from app.services.plugin_registry import RegisteredTool


def tool_signature(tool: RegisteredTool | None) -> str | None:
    if tool is None or not tool.manifest.enabled:
        return None
    identity = {
        "definition": tool.to_read_model().model_dump(mode="json"),
        "entrypoint": tool.manifest.entrypoint,
        "plugin": tool.code_digest,
    }
    if tool.server_name and hasattr(tool.client, "target_identity"):
        identity["target"] = tool.client.target_identity(tool.server_name)
    if tool.manifest.name == "web_search":
        from app.services.web_search import get_search_provider

        identity["search"] = get_search_provider().signature
    canonical = json.dumps(identity, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return sha256(canonical.encode()).hexdigest()
