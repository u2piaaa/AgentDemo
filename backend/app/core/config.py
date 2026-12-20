from dataclasses import dataclass, field
from functools import lru_cache
from hashlib import sha256
import os
from pathlib import Path
import re
from urllib.parse import urlsplit
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.outbound import AuthMode, EndpointMode, loopback, valid_endpoint, valid_key


class ChatOptions(BaseModel):
    """Options for one service only. No editable arbitrary HTTP headers or message overrides."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    protocol: Literal["chat-completions", "responses", "messages"] = "chat-completions"
    endpoint_mode: EndpointMode = "base"
    auth: AuthMode = "auto"
    max_output_tokens: int | None = Field(None, ge=1, le=131072)
    # Local prompt packing only. Never sent as a provider-specific API argument.
    context_max_chars: int | None = Field(None, ge=1000, le=1_000_000)
    token_parameter: Literal["max_tokens", "max_completion_tokens", "omit"] | None = None
    temperature: float | None = Field(None, ge=0, le=2)
    anthropic_version: Literal["2023-06-01", "2026-10-21"] = "2026-10-21"


class McpHttpProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    name: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,40}$")
    url: str = Field(repr=False)
    auth: AuthMode = "auto"
    api_key: str = Field(default="", repr=False, exclude=True)


class ChatProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,40}$")
    base_url: str = Field(repr=False)
    api_key: str = Field(default="", repr=False, exclude=True)
    models: list[str] = Field(min_length=1, max_length=24)
    options: ChatOptions = Field(default_factory=ChatOptions)


@dataclass(frozen=True)
class ModelService:
    """One credential belongs to one explicitly configured endpoint and model."""

    url: str
    model: str
    key: str = field(repr=False)
    allow_keyless_local: bool = True
    variant: str = ""
    dimensions: int | None = None

    @property
    def loopback(self) -> bool:
        return loopback(self.url)

    @property
    def signature(self) -> str | None:
        """Bind indexes and queued work to a service, independently of key rotation."""
        if not self.enabled:
            return None
        address = self.url if self.variant else self.url.rstrip("/")
        identity = f"{address}\0{self.model}"
        if self.variant:
            identity += f"\0{self.variant}"
        if self.dimensions not in (None, 1536):
            identity += f"\0dim={self.dimensions}"
        return sha256(identity.encode()).hexdigest()

    @property
    def enabled(self) -> bool:
        if not self.model.strip() or len(self.model) > 120 or not self.url:
            return False
        if self.dimensions is not None and not 1 <= self.dimensions <= 1536:
            return False
        return valid_endpoint(self.url) and (
            valid_key(self.key) if self.key else self.allow_keyless_local and self.loopback
        )


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True,
    )

    app_name: str = "Personal Agent"
    environment: str = "local"
    database_url: str = Field(
        default="postgresql+asyncpg://agent:agent@localhost:5432/agent_demo",
        repr=False, exclude=True,
    )
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    cors_origin_regex: str | None = r"https?://(localhost|127\.0\.0\.1|\[::1\])(:[0-9]+)?"
    agent_access_token: str = Field(default="", repr=False, exclude=True)
    auth_session_ttl_seconds: int = Field(default=604800, ge=60, le=2592000)
    auth_session_idle_seconds: int = Field(default=86400, ge=60, le=2592000)
    auth_max_sessions: int = Field(default=5, ge=1, le=100)
    auth_rate_window_seconds: int = Field(default=60, ge=1, le=3600)
    auth_rate_ip_limit: int = Field(default=30, ge=1, le=10000)
    auth_rate_account_limit: int = Field(default=10, ge=1, le=1000)
    database_connect_timeout_seconds: float = Field(default=5, gt=0, le=60)
    database_command_timeout_seconds: float = Field(default=15, gt=0, le=300)
    health_timeout_seconds: float = Field(default=2, gt=0, le=30)
    plugin_dir: Path = Path("../plugins")
    # Compatibility only. New deployments set each service independently.
    openai_api_key: str = Field(default="", repr=False, exclude=True)
    openai_base_url: str = ""
    openai_embedding_model: str = ""
    openai_chat_model: str = ""
    deepseek_api_key: str = Field(default="", repr=False, exclude=True)
    llm_provider: str = Field(default="openai-compatible", min_length=1)
    llm_api_key: str = Field(default="", repr=False, exclude=True)
    llm_api_key_required: bool = True
    llm_base_url: str = ""
    llm_chat_model: str = ""
    secondary_llm_base_url: str | None = None
    secondary_llm_chat_model: str | None = None
    secondary_llm_api_key: str | None = Field(default=None, repr=False, exclude=True)
    embedding_base_url: str | None = None
    embedding_model: str | None = None
    embedding_api_key: str | None = Field(default=None, repr=False, exclude=True)
    llm_extra_models: list[str] = Field(default_factory=list, max_length=24)
    secondary_llm_extra_models: list[str] = Field(default_factory=list, max_length=24)
    llm_options: ChatOptions = Field(default_factory=ChatOptions)
    secondary_llm_options: ChatOptions = Field(default_factory=ChatOptions)
    local_llm_options: ChatOptions = Field(default_factory=ChatOptions)
    chat_services: list[ChatProfile] = Field(
        default_factory=list, max_length=24, repr=False, exclude=True,
    )
    desktop_chat_services: list[ChatProfile] = Field(
        default_factory=list, max_length=12, repr=False, exclude=True,
    )
    local_llm_base_url: str = "http://127.0.0.1:8080/v1"
    local_llm_models: list[str] = Field(default_factory=list, max_length=24)
    tool_timeout_seconds: int = 30
    max_tool_output_chars: int = 8000
    llm_request_timeout_seconds: float = Field(default=120, gt=0, le=3600)
    llm_connect_timeout_seconds: float = Field(default=10, gt=0, le=120)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_retry_base_seconds: float = Field(default=0.5, ge=0, le=30)
    llm_retry_max_seconds: float = Field(default=8, ge=0, le=60)
    llm_max_output_tokens: int = Field(default=4096, ge=1, le=131072)
    llm_output_token_parameter: Literal["max_tokens", "max_completion_tokens"] = "max_tokens"
    llm_reasoning_effort: Literal["none", "minimal", "low", "medium", "high", "xhigh", "max"] | None = None
    embedding_dimensions: int = Field(default=1536, ge=1, le=65536)
    embedding_batch_size: int = Field(default=64, ge=1, le=2048)
    embedding_auth: AuthMode = "auto"
    embedding_endpoint_mode: EndpointMode = "base"
    embedding_send_dimensions: bool = False
    rag_rerank_mode: Literal["local", "api"] = "local"
    rag_rerank_auth: AuthMode = "auto"
    rag_rerank_protocol: Literal["jina", "cohere"] = "jina"
    rag_rerank_url: str = ""
    rag_rerank_model: str = ""
    rag_rerank_api_key: str = Field(default="", repr=False, exclude=True)
    rag_rerank_timeout_seconds: float = Field(default=3, gt=0, le=30)
    rag_rerank_candidates: int = Field(default=24, ge=2, le=64)
    agent_memory_message_limit: int = 12
    agent_memory_timeout_seconds: float = Field(default=15, gt=0, le=120)
    agent_memory_input_max_chars: int = Field(default=16000, ge=1000, le=100000)
    agent_run_timeout_seconds: float = Field(default=180, gt=0, le=3600)
    agent_retrieval_timeout_seconds: float = Field(default=12, gt=0, le=120)
    agent_context_max_chars: int = Field(default=48000, ge=1000, le=1_000_000)
    agent_max_steps: int = Field(default=6, ge=1, le=12)
    agent_planner_timeout_seconds: float = Field(default=20, gt=0, le=120)
    agent_planner_max_tools: int = Field(default=8, ge=1, le=24)
    agent_approval_ttl_seconds: int = Field(default=86400, ge=60, le=604800)
    agent_task_max_concurrency: int = 2
    agent_task_default_max_attempts: int = 3
    agent_task_retry_base_seconds: int = 5
    agent_task_lease_seconds: int = 180
    agent_task_heartbeat_seconds: int = 15
    task_schedule_poll_seconds: int = 5
    web_search_provider: str = "disabled"
    web_search_api_key: str = Field(default="", repr=False, exclude=True)
    web_search_auth: AuthMode = "auto"
    web_search_require_confirmation: bool = False
    web_search_rewrite_query: bool = True
    web_search_fetch_results: bool = True
    web_search_fetch_max_pages: int = Field(default=3, ge=0, le=5)
    web_search_allow_domains: str = ""
    web_search_block_domains: str = ""
    web_search_rewrite_timeout_seconds: float = Field(default=4, gt=0, le=20)
    web_search_base_url: str = ""
    web_search_max_results: int = 5
    web_search_timeout_seconds: int = 10
    desktop_mcp_services: list[McpHttpProfile] = Field(
        default_factory=list, max_length=12, repr=False, exclude=True,
    )
    mcp_enabled: bool = True
    mcp_server_enabled: bool = True
    mcp_client_enabled: bool = True
    mcp_config_path: Path = Path("../config/mcp.servers.example.json")
    mcp_server_names: list[str] | None = None
    mcp_allowed_transports: list[str] = Field(
        default_factory=lambda: ["stdio", "http", "streamable-http"]
    )
    mcp_max_tool_timeout_seconds: int = 30
    mcp_remote_enabled: bool = False
    mcp_require_confirmation_by_default: bool = True
    mcp_access_policy: str = "local-only"
    mcp_server_bind_host: str = "127.0.0.1"
    mcp_max_concurrent_tool_calls: int = 4

    @field_validator("chat_services", "desktop_chat_services")
    @classmethod
    def distinct_chat_profiles(cls, items: list[ChatProfile]) -> list[ChatProfile]:
        if len({p.id.casefold() for p in items}) != len(items):
            raise ValueError("Additional chat service IDs must be unique")
        return items

    @property
    def server_origin(self) -> str | None:
        return None

    @property
    def is_server(self) -> bool:
        return self.server_origin is not None

    @property
    def mcp_client_active(self) -> bool:
        return bool(self.mcp_enabled and self.mcp_client_enabled
                    and self.mcp_access_policy != "disabled" and self.mcp_server_names != [])

    def permits_mcp_server(self, name: str) -> bool:
        return self.mcp_client_active and (
            self.mcp_server_names is None or name in self.mcp_server_names
        )

    @property
    def _legacy_primary(self) -> bool:
        # An old key must never follow an edit to the provider address.
        return bool(self.deepseek_api_key) and self.llm_base_url.rstrip("/") in {
            "https://api.deepseek.com", "https://api.deepseek.com/v1",
        }

    @model_validator(mode="after")
    def infer_legacy_provider(self):
        if "llm_provider" not in self.model_fields_set and self._legacy_primary:
            self.llm_provider = "deepseek"
        return self

    @property
    def primary(self) -> ModelService:
        legacy = self.llm_provider == "deepseek" and self._legacy_primary
        return ModelService(
            self.llm_base_url, self.llm_chat_model,
            self.llm_api_key or (self.deepseek_api_key if legacy else ""),
            allow_keyless_local=not self.llm_api_key_required,
        )

    def _independent_service(
        self, url: str | None, model: str | None, key: str | None, legacy_model: str
    ) -> ModelService:
        # None means absent. Even a blank override disables inheritance for
        # this entire role so another host cannot receive a legacy credential.
        if url is None and model is None and key is None:
            if not legacy_model:
                return ModelService("", "", "")
            return ModelService(
                self.openai_base_url, legacy_model, self.openai_api_key, allow_keyless_local=False,
            )
        return ModelService(url or "", model or "", key or "")

    @property
    def secondary(self) -> ModelService:
        return self._independent_service(
            self.secondary_llm_base_url, self.secondary_llm_chat_model,
            self.secondary_llm_api_key, self.openai_chat_model,
        )

    @property
    def embedding(self) -> ModelService:
        service = self._independent_service(
            self.embedding_base_url, self.embedding_model,
            self.embedding_api_key, self.openai_embedding_model,
        )
        return ModelService(
            service.url, service.model, service.key, service.allow_keyless_local,
            variant="full" if self.embedding_endpoint_mode == "full" else "",
            dimensions=self.embedding_dimensions,
        )

    @property
    def reranker(self) -> ModelService:
        return ModelService(
            self.rag_rerank_url if self.rag_rerank_mode == "api" else "",
            self.rag_rerank_model, self.rag_rerank_api_key,
            variant="cohere" if self.rag_rerank_protocol == "cohere" else "",
        )

    @field_validator("local_llm_base_url")
    @classmethod
    def only_loopback(cls, value: str) -> str:
        if not re.fullmatch(
            r"https?://(?:127\.0\.0\.1|localhost|\[::1\])(?::[0-9]{1,5})?"
            r"(?:/[a-zA-Z0-9_-][a-zA-Z0-9._-]*)*/?",
            value,
        ) or urlsplit(value).port == 0:
            raise ValueError("LOCAL_LLM_BASE_URL requires a loopback URL without credentials")
        return value.rstrip("/")


@lru_cache
def get_settings() -> Settings:
    if "AGENTDEMO_SERVER_CONFIG" in os.environ:
        # An explicitly requested server must never fall back to a desktop .env.
        from app.core.server_config import read_server_config

        return read_server_config(os.environ["AGENTDEMO_SERVER_CONFIG"])
    return Settings()
