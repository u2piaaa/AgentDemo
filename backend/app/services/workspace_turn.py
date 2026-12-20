"""Resolve a request's permitted data sources and server-side model routes once."""

import asyncio
from dataclasses import dataclass
from hashlib import sha256
import json
import re
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.response_policy import AnswerStream
from app.core.config import ModelService, Settings
from app.models import (
    Conversation,
    KnowledgeDocument,
    MemoryFact,
    Message,
    WorkspacePreference,
    WorkspacePreset,
)
from app.services import local_encoder, memory_facts, memory_query
from app.services.earlier_messages import CODE_REQUEST, LOCAL_EXCERPT, history_window
from app.services.identifier_matching import evidence_identifiers, identifier_offset, identifiers
from app.services.rag import RagService
from app.services.web_search import get_search_provider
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
    group: str = "primary"

    def describe(self):
        return {"id": self.key, "name": self.name, "provider": self.provider, "host": self.host}


def hostname(url: str):
    return urlsplit(url).hostname or ""


def targets(settings: Settings) -> dict[str, ModelTarget]:
    """Browser requests select an ID only. Never accept an endpoint or key here."""
    result = {}
    if settings.primary.enabled:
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
    def additional(group, service, names, options):
        if not service.enabled:
            return
        for idx, name in enumerate(dict.fromkeys(n.strip() for n in names)):
            if not name or len(name) > 120 or any(ord(c) < 32 for c in name):
                continue
            if group == "secondary":
                key = "openai" if idx == 0 else "second-" + sha256(name.encode()).hexdigest()[:16]
            else:
                key = "api-" + sha256(f"{group}\0{name}".encode()).hexdigest()[:24]
            cfg = settings.model_copy(update={
                "llm_provider": "openai-compatible", "llm_options": options,
                "llm_chat_model": name, "llm_api_key": service.key, "llm_base_url": service.url,
                "deepseek_api_key": "", "llm_api_key_required": not service.loopback,
                "llm_reasoning_effort": None, "llm_output_token_parameter": "max_tokens",
            })
            result[key] = ModelTarget(key, name, cfg.llm_provider, hostname(service.url), cfg, group)

    second = settings.secondary
    additional("secondary", second, [second.model, *settings.secondary_llm_extra_models],
               settings.secondary_llm_options)
    for prefix, profiles in (("custom", settings.chat_services), ("desktop", settings.desktop_chat_services)):
        for profile in profiles:
            service = ModelService(profile.base_url, profile.models[0], profile.api_key)
            additional(f"{prefix}:{profile.id}", service, profile.models, profile.options)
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
            "llm_output_token_parameter": "max_tokens", "llm_options": settings.local_llm_options,
        })
        result[key] = ModelTarget(key, name, "loopback", urlsplit(endpoint).netloc, cfg, "local")
    result["local"] = ModelTarget(
        "local",
        "本地摘录",
        "extractive",
        "本机",
        settings.model_copy(update={"llm_chat_model": "本地摘录", "llm_provider": "extractive"}),
        "extractive",
    )
    return result


def endpoint_signature(route: ModelTarget) -> str:
    if route.key == "local":
        return "local"
    url = urlsplit(route.settings.llm_base_url)
    # A route can move to another port or path without its display name or
    # hostname changing. Exclude credentials, queries and fragments.
    parts = [url.scheme, url.hostname, url.port, url.path.rstrip("/")]
    options = route.settings.llm_options
    if options.protocol != "chat-completions" or options.endpoint_mode != "base" or options.auth != "auto":
        parts.extend([options.protocol, options.auth, options.endpoint_mode, url.path])
    return sha256(json.dumps(parts).encode()).hexdigest()


def route_groups(routes: dict[str, ModelTarget]) -> list[list[str]]:
    """Candidates must share the same configured endpoint and credential source."""
    groups: dict[str, list[str]] = {}
    for key, route in routes.items():
        groups.setdefault(route.group, []).append(key)
    return [keys for keys in groups.values() if len(keys) >= 2]


_ANALYSIS = re.compile(
    r"深入|深度分析|推导|推理|论证|证明|逐步|多步|逐项分析|权衡|利弊|根因|排查|架构设计|"
    r"重构|代码审查|对比分析|综合分析|可行性|风险分析|方案设计|"
    r"\b(?:reasoning|prove|derive|debug|refactor|trade[ -]?offs?|step[ -]by[ -]step|"
    r"root cause|deep dive|in depth|code review|design a system)\b",
    re.IGNORECASE,
)


def choose_lane(prompt: str) -> tuple[int, str]:
    """Transparent prompt-only rules. No extra inference and no use of private history."""
    text = prompt.strip()
    if len(text) >= 1200:
        return 1, "长问题"
    if _ANALYSIS.search(text):
        return 1, "分析与推理"
    if len(re.findall(r"[?？]", text)) >= 3 or len(
        re.findall(r"^\s*(?:[-*]|[0-9]+[.、)])\s*\S", text, re.MULTILINE)
    ) >= 4:
        return 1, "多项问题"
    return 0, "常规问题"


def model_catalog(settings: Settings) -> dict:
    routes = targets(settings)
    # Report incomplete roles, never raw addresses, provider responses or credentials.
    incomplete = []
    for role, service in (("primary", settings.primary), ("secondary", settings.secondary),
                          ("embedding", settings.embedding), ("rerank", settings.reranker)):
        if role == "rerank" and settings.rag_rerank_mode != "api":
            continue
        if not service.enabled and (service.url or service.model or role == "rerank"):
            incomplete.append(role)
    active_groups = {route.group for route in routes.values()}
    if (any(f"custom:{p.id}" not in active_groups for p in settings.chat_services)
            or any(f"desktop:{p.id}" not in active_groups for p in settings.desktop_chat_services)):
        incomplete.append("custom")
    search = get_search_provider(settings)
    if search.name != "disabled" and search.problem:
        incomplete.append("search")
    return {
        "search": {
            **search.describe(),
            "require_confirmation": settings.web_search_require_confirmation,
            "rewrite": settings.web_search_rewrite_query, "fetch": settings.web_search_fetch_results,
        },
        "mcp_client": settings.mcp_client_active,
        "agent_max_steps": settings.agent_max_steps,
        "models": [
            {**route.describe(), "group": route.group,
             "protocol": route.settings.llm_options.protocol if route.key != "local" else "extractive"}
            for route in routes.values()
        ],
        "embedding_dimensions": settings.embedding_dimensions if settings.embedding.enabled else None,
        "rerank_protocol": settings.rag_rerank_protocol if settings.reranker.enabled else None,
        "incomplete_services": incomplete,
        "default_id": next(iter(routes)),
        "route_groups": route_groups(routes),
        "local_encoder": local_encoder.MODEL_ID if local_encoder.available() else None,
        "embedding_host": hostname(settings.embedding.url) if settings.embedding.enabled else None,
        "rerank_host": hostname(settings.reranker.url) if settings.reranker.enabled else None,
    }


def _coverage_notice(codes: tuple[str, ...], citations: list[dict], excerpt: str = "") -> str:
    """Count only the titles and excerpts that survived the current turn's limits."""
    if len(codes) < 2:
        return ""
    missing = set(codes)
    for item in citations:
        missing -= evidence_identifiers(item["title"], item["content"])
    if excerpt:
        missing -= evidence_identifiers("", excerpt)
    labels = "、".join(code.upper() for code in codes if code in missing)
    return f"\n\n本轮引文未覆盖 {labels}。" if labels else ""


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

    def local_answer(
        self, query: str, citations: list[dict], history: list[dict], *, earlier: str = "",
    ) -> str:
        if self.stateless:
            return "无记忆模式没有读取资料或历史。本地摘录仅查找原文，生成回答请选用对话模型。"
        codes = identifiers(query)
        if not citations and self.snapshot.get("graph_status") == "budget":
            return "本轮上下文容纳不了两条关联原文。请缩短问题，或新建对话后重试。"
        if citations or earlier:
            blocks = [
                f"**[{c.get('source_number', i)}] {c['title']}**"
                + (f" · {c['metadata']['recorded_at'][:10]}\n\n" if (c.get("metadata") or {}).get("memory_id")
                   else f" · 第 {c['chunk_index'] + 1} 段\n\n")
                + "\n".join("> " + line for line in c["content"].splitlines())
                for i, c in enumerate(citations, 1)
            ]
            if earlier:
                quoted = "\n".join("> " + line for line in earlier.splitlines())
                blocks.append("匹配到本对话的较早原文。\n\n" + quoted)
            return "\n\n".join(blocks) + _coverage_notice(codes, citations, earlier)
        # A miss must not echo an arbitrary prior answer or recursively quote previous misses.
        terms = set(RagService._keyword_terms(query)) - {"这个", "项目", "记录", "哪个", "的是"}
        if self.snapshot.get("auto_memory") and memory_query.timeline(query) != "current":
            return "在当前范围内没有找到对应的历史版本。可以在长期记忆中查看变更。" + _coverage_notice(codes, citations)
        names = memory_query.project_names(query)
        person = memory_query.actor(query)
        keys = memory_query.intents(query)
        best, excerpt, score = None, "", 0
        for message in reversed(history):
            text = message["content"]
            if text.strip().casefold() == query.strip().casefold():
                continue
            if message["role"] == "assistant" and re.match(LOCAL_EXCERPT, text):
                continue
            if person and person not in text:
                continue
            if names and not any(n in memory_query.normalize(text) for n in names):
                continue
            if (person or names) and not memory_query.attribute_matches(keys, text):
                continue
            if message["role"] == "user" and (
                text.endswith(("？", "?")) or (codes and re.search(CODE_REQUEST, text))
            ):
                continue
            offset = identifier_offset(text, codes) if codes else None
            if codes and offset is None:
                continue
            lowered = text.casefold()
            matched = [term for term in terms if term in lowered]
            rank = sum(map(len, matched))
            if rank > score:
                index = offset if offset is not None else lowered.index(max(matched, key=len))
                excerpt = history_window(text, index, codes, before=400)
                role = "提问" if message["role"] == "user" else "回答"
                best = f"匹配到本对话中的{role}原文。\n\n" + "\n".join(
                    "> " + line for line in excerpt.splitlines()
                )
                score = rank
        answer = best or "在当前范围内没有找到匹配的原文。可以换个关键词，或检查资料范围。"
        return answer + _coverage_notice(codes, citations, excerpt)

    async def compare(
        self, prompt, context, history, sanitize, report=None, deadline: float | None = None
    ) -> tuple[str, list[dict], ModelRoute]:
        """Only the final read-only model step fans out. Never replay the graph."""

        async def generate(gateway, target):
            try:
                stream = AnswerStream()
                batch = []
                flushed = 0
                clock = asyncio.get_running_loop().time
                update_at = clock() + 0.12
                async with asyncio.timeout_at(deadline):
                    async for token in gateway.stream_reply(
                        model_name=target["name"],
                        prompt=prompt,
                        context=context,
                        history=history,
                    ):
                        chunk = stream.push(token)
                        if not chunk or not report:
                            continue
                        batch.append(chunk)
                        # Report differences only. The full result replaces this draft
                        # on success or failure, and only a successful result is saved.
                        if stream.sent >= 16 and (clock() >= update_at or stream.sent - flushed >= 256):
                            report(finished, None, {"id": target["id"], "text": "".join(batch)})
                            batch.clear()
                            flushed = stream.sent
                            update_at = clock() + 0.12
                result = stream.finish(sanitize)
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

        # Show each model as it generates. Choose the continuation in selection order.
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
    *,
    prompt: str = "",
) -> WorkspaceTurn:
    available = targets(settings)
    ids = options.model_ids or [next(iter(available))]
    if any(k not in available for k in ids):
        raise HTTPException(422, "所选模型已不可用，请重新选择")
    try:
        options = WorkspaceOptions.model_validate({**options.model_dump(), "model_ids": ids})
    except ValueError:
        raise HTTPException(422, "请重新选择模型和画像") from None
    choice = None
    if options.auto_route:
        if not any(set(ids).issubset(group) for group in route_groups(available)):
            raise HTTPException(422, "自动选择需要同一服务中配置的两个模型")
        frozen = previous.get("auto_choice") if previous else None
        if frozen:
            lane, reason = frozen["selected"], frozen["reason"]
        else:
            lane, reason = choose_lane(prompt)
        choice = {
            "candidates": [available[k].describe() for k in ids],
            "selected": lane,
            "reason": reason,
        }
        ids = [ids[lane]]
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
        **({"auto_choice": choice} if choice else {}),
        "persona": persona_name,
        "profile_revision": sha256(preferences.encode()).hexdigest() if preferences else None,
    }
    if not previous or "endpoints" in previous:
        snapshot["endpoints"] = [endpoint_signature(available[k]) for k in options.model_ids]
    if WorkspaceTurn(options, snapshot, gateways).tools and (not previous or "search_service" in previous):
        snapshot["search_service"] = [
            get_search_provider(settings).signature, settings.web_search_rewrite_query,
            settings.web_search_require_confirmation, settings.web_search_fetch_results,
        ]
    if options.semantic:
        snapshot["retrieval_services"] = [settings.embedding.signature, settings.reranker.signature]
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
    snapshot["graph_recall"] = (
        options.graph_recall and options.scope.edition == "current"
        and options.scope.mode in {"universal", "spaces", "items"}
    )
    limits = [
        available[key].settings.llm_options.context_max_chars for key in ids
        if key != "local" and available[key].settings.llm_options.context_max_chars is not None
    ]
    if limits:
        snapshot["context_max_chars"] = min(settings.agent_context_max_chars, *limits)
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
    prompt: str,
) -> dict | None:
    """Freeze user intent, never credentials or full profile text, at queue admission."""
    if conversation and (getattr(conversation, "metadata_", None) or {}).get("import_digest"):
        raise HTTPException(409, "归档只能通过独立副本继续")
    if not options and conversation and getattr(conversation, "last_workspace", None):
        options = WorkspaceOptions.model_validate(conversation.last_workspace)
    if not options:
        return None
    if options.agent_mode:
        raise HTTPException(422, "分步执行需要逐次核对操作，请在对话中使用或切回普通模式。")
    turn = await resolve_turn(session, user_id, settings, options, prompt=prompt)
    if conversation:
        await bind_scope(session, conversation, turn, background=True)
    return turn.snapshot


async def validate_pending_workspace(
    session: AsyncSession,
    user_id: UUID | None,
    settings: Settings,
    metadata: dict,
    conversation_id: UUID,
) -> None:
    """A stale scope or deleted source cannot grant a new confirmation."""
    if user_id is None:
        raise HTTPException(409, "原会话已不可用")
    previous = metadata["workspace"]
    options = WorkspaceOptions.model_validate(previous["options"])
    await resolve_turn(session, user_id, settings, options, previous)
    ids, memories = set(), {}
    for item in metadata.get("citations", []):
        evidence = item.get("metadata") or {}
        if evidence.get("memory_id"):
            memories[UUID(evidence["memory_id"])] = (evidence.get("revision"), evidence.get("retired_at"))
        else:
            ids.add(UUID(item["document_id"]))
    if memories:
        stmt = memory_facts.visible(
            select(MemoryFact).where(MemoryFact.id.in_(memories)), user_id, options.scope,
        )
        current = {
            f.id: (f.revision, f.retired_at.isoformat() if f.retired_at else None)
            for f in await session.scalars(stmt)
        }
        if current != memories or not await memory_facts.enabled(session, user_id):
            raise HTTPException(409, "审批中的记忆已停用或更新，请取消原审批并重新提问")
    if ids:
        service = RagService(session, user_id, scope=options.scope)
        statement = service._scope_statement(
            select(KnowledgeDocument.id).where(KnowledgeDocument.id.in_(ids)), conversation_id, True
        )
        if set(await session.scalars(statement)) != ids:
            raise HTTPException(409, "审批中的引用已变更，请取消原审批并重新提问")
