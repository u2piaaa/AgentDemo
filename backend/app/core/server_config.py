"""The server reads exactly one operator-provided file, never a desktop profile."""

import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from pydantic import Field, ValidationError, field_validator
from pydantic_settings import SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from app.core.config import Settings


class ConfigurationError(ValueError):
    """Messages are safe to print even if input contains credentials."""


class ServerSettings(Settings):
    model_config = SettingsConfigDict(env_file=None, extra="forbid", strict=True)
    origin: str
    database_url: str = Field(repr=False, exclude=True)

    def __init__(self, **options):
        if not options.keys() <= _ALLOWED:
            raise ConfigurationError("Unsupported option in the server configuration.")
        super().__init__(
            **options,
            environment="server",
            plugin_dir=Path(__file__).resolve().parents[3] / "plugins",
            cors_origins=[],
            cors_origin_regex=None,
            mcp_enabled=False,
            mcp_server_enabled=False,
            mcp_client_enabled=False,
            mcp_access_policy="disabled",
            web_search_require_confirmation=True,
            web_search_fetch_results=False,
        )

    @property
    def server_origin(self) -> str:
        return self.origin

    @classmethod
    def settings_customise_sources(cls, settings_cls, init_settings, **kwargs):
        # Ignore ambient DATABASE_URL, vendor keys, dotenv and file secrets alike.
        return (init_settings,)

    @field_validator("origin")
    @classmethod
    def single_browser_origin(cls, value: str) -> str:
        parsed = urlsplit(value)
        host = parsed.hostname or ""
        port = parsed.port
        if (
            not host
            or len(host) > 253
            or any(
                not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                for part in host.split(".")
            )
        ):
            raise ValueError("Expected a DNS name or IPv4 host")
        if parsed.scheme != "https" and not (
            parsed.scheme == "http" and host in {"127.0.0.1", "localhost"}
        ):
            raise ValueError("HTTP requires a loopback origin")
        default = 443 if parsed.scheme == "https" else 80
        suffix = "" if port in (None, default) else f":{port}"
        if port == 0 or value != f"{parsed.scheme}://{host}{suffix}":
            raise ValueError("Expected one canonical origin without a path")
        return value

    @field_validator("database_url")
    @classmethod
    def dedicated_database(cls, value: str) -> str:
        try:
            url = make_url(value)
            valid = (
                url.drivername == "postgresql+asyncpg"
                and url.host
                and url.port
                and 1 <= url.port <= 65535
                and url.username
                and url.username.casefold() != "postgres"
                and url.password
                and url.password.strip()
                and url.database
                and url.database not in {"postgres", "template0", "template1"}
                and not (url.username == "agent" and url.password == "agent")
                and not url.query
            )
        except (ArgumentError, ValueError):
            valid = False
        if not valid:
            raise ValueError("Specify a separate database and a non-admin login")
        return value


# Keep the same service names and options as the product settings. Do not let
# desktop files, host tools or new Settings fields silently become server inputs.
_ALLOWED = frozenset(
    """
    origin database_url
    auth_session_ttl_seconds auth_session_idle_seconds auth_max_sessions
    auth_rate_window_seconds auth_rate_ip_limit auth_rate_account_limit
    database_connect_timeout_seconds database_command_timeout_seconds health_timeout_seconds
    llm_provider llm_base_url llm_chat_model llm_api_key llm_api_key_required
    llm_extra_models llm_options llm_request_timeout_seconds llm_connect_timeout_seconds
    llm_max_retries llm_retry_base_seconds llm_retry_max_seconds llm_max_output_tokens
    llm_output_token_parameter llm_reasoning_effort
    secondary_llm_base_url secondary_llm_chat_model secondary_llm_api_key
    secondary_llm_extra_models secondary_llm_options chat_services
    embedding_base_url embedding_model embedding_api_key embedding_dimensions
    embedding_batch_size embedding_auth embedding_endpoint_mode embedding_send_dimensions
    rag_rerank_mode rag_rerank_url rag_rerank_model rag_rerank_api_key
    rag_rerank_auth rag_rerank_protocol rag_rerank_timeout_seconds rag_rerank_candidates
    web_search_provider web_search_base_url web_search_api_key web_search_auth
    web_search_rewrite_query web_search_allow_domains web_search_block_domains
    web_search_rewrite_timeout_seconds web_search_timeout_seconds web_search_max_results
    """.split()
)


def _unique(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(pairs) != len(result):
        raise ConfigurationError("Duplicate JSON property in the server configuration.")
    return result


def read_server_config(location: str) -> ServerSettings:
    path = Path(location)
    if not path.is_absolute() or not path.is_file():
        raise ConfigurationError("AGENTDEMO_SERVER_CONFIG must be an absolute file path.")
    try:
        options = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique)
    except (OSError, RecursionError, ValueError):
        raise ConfigurationError("Cannot read a unique UTF-8 JSON server configuration.") from None
    if not isinstance(options, dict):
        raise ConfigurationError("Expected a server configuration object.")
    try:
        return ServerSettings(**options)
    except ValidationError as exc:
        fields = sorted(
            {
                str(err["loc"][0])
                for err in exc.errors(include_input=False)
                if err["loc"] and err["loc"][0] in _ALLOWED
            }
        )
        names = ", ".join(fields) or "configuration"
        raise ConfigurationError(f"Invalid server settings ({names}).") from None
