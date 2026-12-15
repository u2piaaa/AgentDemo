"""Resolve a request's permitted data sources and server-side model routes once."""

import asyncio
from dataclasses import dataclass
from hashlib import sha256
import json
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models import (
    Conversation,
    KnowledgeDocument,
    Message,
    WorkspacePreference,
    WorkspacePreset,
)
from app.services.rag import RagService
from app.services.library import owned, require_spaces, selected_items
from app.services.model_gateway import ModelGateway, ModelRoute
from app.workspace_schemas import MemoryScope, WorkspaceOptions


@dataclass
class ModelTarget:
    key: str
    name: str
    provider: str
    host: str
    settings: Settings

    def describe(self):
        return {"id": self.key, "name": self.name, "provider": self.provider, "host": self.host}


def hostname(url: str):
    return urlsplit(url).hostname or ""


def targets(settings: Settings) -> dict[str, ModelTarget]:
    """Browser requests select an ID only. Never accept an endpoint or key here."""
    result = {}
    if (
        settings.llm_api_key
        or not settings.llm_api_key_required
        or (settings.llm_provider == "deepseek" and settings.deepseek_api_key)
    ):
        for idx, name in enumerate([settings.llm_chat_model, *settings.llm_extra_models]):
            name = name.strip()
            if not name or len(name) > 120 or any(r.name == name for r in result.values()):
                continue
            key = "default" if idx == 0 else "extra-" + sha256(name.encode()).hexdigest()[:16]
            result[key] = ModelTarget(
                key,
                name,
                settings.llm_provider,
                hostname(settings.llm_base_url),
                settings.model_copy(update={"llm_chat_model": name}),
            )
    if (
        settings.openai_api_key
        and settings.openai_chat_model
        and not any(
            r.name == settings.openai_chat_model and r.host == hostname(settings.openai_base_url)
            for r in result.values()
        )
    ):
        cfg = settings.model_copy(
            update={
                "llm_provider": "openai-compatible",
                "llm_chat_model": settings.openai_chat_model,
                "llm_api_key": settings.openai_api_key,
                "llm_base_url": settings.openai_base_url,
                "llm_api_key_required": True,
                "llm_reasoning_effort": None,
            }
        )
        result["openai"] = ModelTarget(
            "openai", cfg.llm_chat_model, cfg.llm_provider, hostname(cfg.llm_base_url), cfg
        )
    # A separate optional loopback provider can be compared with a remote
    # model. Never forward provider credentials or require a hosted account.
    endpoint = settings.local_llm_base_url
    for raw in settings.local_llm_models:
        name = raw.strip()
        if not name or len(name) > 120:
            continue
        key = "loop-" + sha256(f"{endpoint}/{name}".encode()).hexdigest()[:16]
        cfg = settings.model_copy(update={
            "llm_provider": "loopback", "llm_chat_model": name,
            "llm_base_url": endpoint, "llm_api_key": "", "deepseek_api_key": "",
            "llm_api_key_required": False, "llm_reasoning_effort": None,
            "llm_output_token_parameter": "max_tokens",
        })
        result[key] = ModelTarget(key, name, "loopback", urlsplit(endpoint).netloc, cfg)
    result["local"] = ModelTarget(
        "local",
        "本地摘录",
        "extractive",
        "本机",
        settings.model_copy(update={"llm_chat_model": "本地摘录", "llm_provider": "extractive"}),
    )
    return result


def model_catalog(settings: Settings) -> dict:
    routes = targets(settings)
    return {
        "models": [route.describe() for route in routes.values()],
        "default_id": next(iter(routes)),
        "embedding_host": hostname(settings.openai_base_url) if settings.openai_api_key else None,
        "rerank_host": hostname(settings.rag_rerank_url)
        if settings.rag_rerank_mode == "api"
        else None,
    }


@dataclass
class WorkspaceTurn:
    options: WorkspaceOptions
    snapshot: dict
    gateways: list[ModelGateway]

    @property
    def stateless(self):
        return self.options.scope.mode == "none"

    @property
    def local(self):
        return self.options.model_ids == ["local"]

    @property
    def summaries(self):
        return self.options.summaries_enabled and not self.local and not self.stateless

    @property
    def tools(self):
        if self.local or self.stateless:
            return False
        if self.options.tools_enabled is not None:
            return self.options.tools_enabled
        return all(m["provider"] != "loopback" for m in self.snapshot["models"])

    def local_answer(self, query: str, citations: list[dict], history: list[dict]) -> str:
        if self.stateless:
            return "无记忆模式没有读取资料或历史。本地摘录仅查找原文，生成回答请选用对话模型。"
        if citations:
            blocks = [
                f"**[{i}] {c['title']}** · 第 {c['chunk_index'] + 1} 段\n\n"
                + "\n".join("> " + line for line in c["content"].splitlines())
                for i, c in enumerate(citations, 1)
            ]
            return "\n\n".join(blocks)
        # A miss must not echo an arbitrary prior answer or recursively quote previous misses.
        terms = set(RagService._keyword_terms(query)) - {"这个", "项目", "记录", "哪个", "的是"}
        best, score = None, 0
        for message in reversed(history):
            text = message["content"]
            if text.strip().casefold() == query.strip().casefold():
                continue
            if message["role"] == "assistant" and text.startswith(
                ("**[", "在当前范围内没有找到", "匹配到本对话中的")
            ):
                continue
            lowered = text.casefold()
            matched = [term for term in terms if term in lowered]
            rank = sum(map(len, matched))
            if rank > score:
                index = lowered.index(max(matched, key=len))
                start = max(0, index - 400)
                excerpt = text[start : start + 1200]
                role = "提问" if message["role"] == "user" else "回答"
                best = f"匹配到本对话中的{role}原文。\n\n" + "\n".join(
                    "> " + line for line in excerpt.splitlines()
                )
                score = rank
        return best or "在当前范围内没有找到匹配的原文。可以换个关键词，或检查资料范围。"

    async def compare(
        self, prompt, context, history, sanitize, report=None, deadline: float | None = None
    ) -> tuple[str, list[dict], ModelRoute]:
        """Only the final read-only model step fans out. Never replay the graph."""

        async def generate(gateway, target):
            try:
                parts = []
                async with asyncio.timeout_at(deadline):
                    async for token in gateway.stream_reply(
                        model_name=target["name"],
                        prompt=prompt,
                        context=context,
                        history=history,
                    ):
                        parts.append(token)
                result = sanitize("".join(parts))
                if not result.strip():
                    raise ValueError("Empty answer")
                return {**target, "content": result}
            except Exception as exc:
                # Do not send provider errors, request bodies or headers to the browser.
                return {
                    **target,
                    "content": "",
                    "error": (
                        "模型响应超时" if isinstance(exc, TimeoutError) else "模型未能完成回答"
                    ),
                }

        # A lane is visible only after sanitizing its complete output. Report in
        # completion order, but determine the continuation in the user's order.
        finished = 0

        async def lane(gateway, target):
            nonlocal finished
            answer = await generate(gateway, target)
            finished += 1
            if report:
                report(finished, answer)
            return answer

        if report:
            report(0, None)
        async with asyncio.TaskGroup() as group:
            jobs = [
                group.create_task(lane(g, target))
                for g, target in zip(self.gateways, self.snapshot["models"], strict=True)
            ]
        answers = [job.result() for job in jobs]
        index = next((i for i, answer in enumerate(answers) if answer["content"]), None)
        if index is None:
            raise RuntimeError("所选模型都未能完成回答，请检查服务配置或切换为本地摘录。")
        answers[index]["primary"] = True
        return answers[index]["content"], answers, self.gateways[index].route("comparison", prompt)


async def resolve_turn(
    session: AsyncSession,
    user_id: UUID,
    settings: Settings,
    options: WorkspaceOptions,
    previous: dict | None = None,
) -> WorkspaceTurn:
    available = targets(settings)
    ids = options.model_ids or [next(iter(available))]
    if any(k not in available for k in ids):
        raise HTTPException(422, "所选模型已不可用，请重新选择")
    try:
        options = WorkspaceOptions.model_validate({**options.model_dump(), "model_ids": ids})
    except ValueError:
        raise HTTPException(422, "请重新选择模型和画像") from None
    spaces = await require_spaces(session, user_id, options.scope.space_ids)
    persona_name = None
    style = {}
    if options.include_global:
        row = await session.get(WorkspacePreference, user_id)
        general = [t["label"] for t in row.traits if t["enabled"]] if row else []
        if general:
            style["general_preferences"] = general
    if options.persona_id:
        profile = await owned(session, WorkspacePreset, user_id, options.persona_id)
        if profile.kind != "persona":
            raise HTTPException(422, "所选预设不是个人画像")
        persona_name = profile.name
        style.update(
            style=profile.instructions,
            preferences=[t["label"] for t in profile.traits if t["enabled"]],
        )
    preferences = json.dumps(style, ensure_ascii=False) if style else ""
    gateways, models = [], []
    for key in ids:
        target = available[key]
        config = target.settings
        if options.effort:
            config = config.model_copy(update={"llm_reasoning_effort": options.effort})
        gateway = ModelGateway(config)
        gateway.persona = preferences
        gateways.append(gateway)
        models.append(target.describe())
    snapshot = {
        "options": options.model_dump(mode="json"),
        "spaces": [{"id": str(s.id), "name": s.name, "revision": s.revision} for s in spaces],
        "models": models,
        "persona": persona_name,
        "profile_revision": sha256(preferences.encode()).hexdigest() if preferences else None,
    }
    if options.include_global:
        snapshot["global_count"] = len(style.get("general_preferences", []))
    if options.scope.mode == "items":
        snapshot["items"] = await selected_items(
            session, user_id, options.scope.item_ids, options.scope.edition
        )
    if previous:
        # Old queue entries predate the optional document selection field.
        previous = {
            **previous,
            "options": WorkspaceOptions.model_validate(previous["options"]).model_dump(mode="json"),
        }
    if previous and any(previous.get(key) != snapshot[key] for key in snapshot):
        raise HTTPException(409, "资料、空间、画像或模型配置已变化，请重新核对选项后提交")
    return WorkspaceTurn(options, snapshot, gateways)


async def bind_scope(
    session: AsyncSession, conversation: Conversation, turn: WorkspaceTurn, *, background=False
):
    """A different retrieval boundary always starts a fresh thread, including after reload."""
    saved = conversation.memory_scope
    requested = turn.options.scope
    if saved and MemoryScope.model_validate(saved) != requested:
        raise HTTPException(409, "切换资料范围需要开启新对话")
    if not saved and requested != MemoryScope():
        has_messages = await session.scalar(
            select(Message.id).where(Message.conversation_id == conversation.id).limit(1)
        )
        if has_messages:
            raise HTTPException(409, "原有对话包含其他上下文，请切换到新对话")
    if saved and background:
        # A delayed job must not change the model and privacy options of the interactive composer.
        return
    conversation.metadata_ = {
        **(conversation.metadata_ or {}),
        "memory_scope": requested.model_dump(mode="json"),
        "last_workspace": turn.snapshot["options"],
    }


async def task_workspace(
    session: AsyncSession,
    user_id: UUID,
    settings: Settings,
    conversation: Conversation | None,
    options: WorkspaceOptions | None,
) -> dict | None:
    """Freeze user intent, never credentials or full profile text, at queue admission."""
    if conversation and (getattr(conversation, "metadata_", None) or {}).get("import_digest"):
        raise HTTPException(409, "归档只能通过独立副本继续")
    if not options and conversation and getattr(conversation, "last_workspace", None):
        options = WorkspaceOptions.model_validate(conversation.last_workspace)
    if not options:
        return None
    turn = await resolve_turn(session, user_id, settings, options)
    if conversation:
        await bind_scope(session, conversation, turn, background=True)
    return turn.snapshot


async def validate_pending_workspace(
    session: AsyncSession,
    user_id: UUID | None,
    settings: Settings,
    metadata: dict,
) -> None:
    """A stale scope or deleted source cannot grant a new confirmation."""
    if user_id is None:
        raise HTTPException(409, "原会话已不可用")
    previous = metadata["workspace"]
    options = WorkspaceOptions.model_validate(previous["options"])
    await resolve_turn(session, user_id, settings, options, previous)
    ids = {
        UUID(item["document_id"])
        for item in metadata.get("citations", [])
        if (item.get("metadata") or {}).get("item_id")
    }
    if ids:
        service = RagService(session, user_id, scope=options.scope)
        statement = service._scope_statement(
            select(KnowledgeDocument.id).where(KnowledgeDocument.id.in_(ids)), None, True
        )
        if set(await session.scalars(statement)) != ids:
            raise HTTPException(409, "审批中的引用已变更，请取消原审批并重新提问")
