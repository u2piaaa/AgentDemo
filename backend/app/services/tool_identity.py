"""Private, deterministic identity of the action shown for approval."""

from hashlib import sha256
import json

from app.services.plugin_registry import RegisteredTool


def tool_signature(tool: RegisteredTool | None, *, search_page: bool = False) -> str | None:
    if tool is None or not tool.manifest.enabled:
        return None
    identity = {
        "definition": tool.to_read_model().model_dump(mode="json"),
        "entrypoint": tool.manifest.entrypoint,
        "plugin": tool.code_digest,
    }
    if tool.server_name and hasattr(tool.client, "target_identity"):
        identity["target"] = tool.client.target_identity(tool.server_name)
    if tool.manifest.name == "web_search" or search_page:
        from app.core.config import get_settings
        from app.services.web_search import get_search_provider

        settings = get_settings()
        provider = get_search_provider(settings)
        identity["search"] = (
            provider.signature, settings.web_search_fetch_results, provider.pages, provider.allow,
            provider.block, provider.invalid_domain, search_page,
        )
    canonical = json.dumps(identity, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return sha256(canonical.encode()).hexdigest()
