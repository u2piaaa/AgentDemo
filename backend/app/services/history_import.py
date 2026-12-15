"""Local history readers. Only visible text on the active path becomes a message."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import cached_property
from hashlib import sha256
import json
import re
from uuid import UUID
from zipfile import BadZipFile
import zlib

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.response_policy import AgentResponsePolicy, RAW_TOOL_PROTOCOL_RE
from app.models import Conversation, Message
from app.models.base import utc_now
from app.services.file_import import zip_member
from app.services.library import owned
from app.workspace_schemas import MemoryScope, WorkspaceOptions

MAX_HISTORY_BYTES = 64 * 1024 * 1024
MAX_MESSAGES = 50_000


@dataclass
class Thread:
    title: str
    platform: str
    messages: list[tuple[str, str]]
    started: datetime | None

    @cached_property
    def digest(self) -> str:
        data = json.dumps([self.platform, self.title, self.messages], ensure_ascii=False)
        return sha256(data.encode()).hexdigest()


def active_path(thread: dict) -> list[dict]:
    mapping = thread["mapping"]
    if not isinstance(mapping, dict) or len(mapping) > MAX_MESSAGES:
        raise ValueError
    cursor = thread.get("current_node")
    if not cursor:
        leaves = [k for k, n in mapping.items() if not n.get("children")]
        if len(leaves) != 1:
            raise ValueError("No unambiguous active path")
        cursor = leaves[0]
    result, seen = [], set()
    while cursor:
        if cursor not in mapping or cursor in seen:
            raise ValueError("Invalid branch")
        seen.add(cursor)
        node = mapping[cursor]
        if node.get("message"):
            result.append(node["message"])
        cursor = node.get("parent")
    return result[::-1]


def message_text(record: dict) -> tuple[str, str] | None:
    author = record.get("author") or {}
    role = author.get("role") or record.get("role") or record.get("sender")
    if role == "human":
        role = "user"
    if role not in ("user", "assistant") or record.get("recipient") not in (None, "all"):
        return None
    if (record.get("metadata") or {}).get("is_visually_hidden_from_conversation"):
        return None
    content = record.get("content") or record.get("text", "")
    if isinstance(content, dict):
        if content.get("content_type") not in (None, "text", "multimodal_text"):
            return None
        content = content.get("parts", [])
    if isinstance(content, list):
        content = "\n".join(
            part if isinstance(part, str) else part.get("text", "")
            for part in content
            if isinstance(part, str) or (isinstance(part, dict) and part.get("type") == "text")
        )
    if not isinstance(content, str) or len(content) > 1_000_000 or "\x00" in content:
        raise ValueError("Invalid content")
    if role == "assistant":
        policy = AgentResponsePolicy()
        content = RAW_TOOL_PROTOCOL_RE.sub("", content)
        if policy._contains_raw_tool_protocol(content):
            content = "\n".join(
                line
                for line in content.splitlines()
                if not policy._contains_raw_tool_protocol(line)
            )
    if not content.strip():
        return None
    return role, content.strip()


def timestamp(value) -> datetime | None:
    try:
        if isinstance(value, (float, int)):
            result = datetime.fromtimestamp(value, tz=UTC)
        else:
            result = datetime.fromisoformat(str(value))
            if not result.tzinfo:
                result = result.replace(tzinfo=UTC)
        result = result.astimezone(UTC)
        return result if 1970 <= result.year <= 9998 else None
    except (OSError, ValueError, TypeError, OverflowError):
        return None


def parse_threads(filename: str, data: bytes) -> list[Thread]:
    try:
        if filename.lower().endswith(".zip"):
            data = zip_member(data, "conversations.json", MAX_HISTORY_BYTES)
        elif not filename.lower().endswith(".json"):
            raise HTTPException(415, "请选择会话 JSON 或包含 conversations.json 的 ZIP")
        raw = json.loads(data.decode("utf-8-sig"))
        if isinstance(raw, dict):
            raw = raw.get("conversations", [raw])
        if not isinstance(raw, list) or len(raw) > 5000:
            raise ValueError
        result, total = [], 0
        for thread in raw:
            if "mapping" in thread:
                platform, rows = "ChatGPT", active_path(thread)
            elif "chat_messages" in thread:
                platform, rows = "Claude", thread["chat_messages"]
            elif thread.get("format") == "agentdemo.visible.v1":
                platform, rows = thread["platform"], thread["messages"]
                if platform not in ("Codex", "Claude Code") or not isinstance(rows, list):
                    raise ValueError
                if any(
                    set(row) != {"role", "content"}
                    or not isinstance(row["content"], str)
                    or row["role"] not in ("user", "assistant")
                    for row in rows
                ):
                    raise ValueError
            else:
                platform, rows = "JSON", thread.get("messages", [])
            total += len(rows)
            if total > MAX_MESSAGES:
                raise HTTPException(413, "请分批导入，每批最多 5 万条消息")
            messages = [pair for m in rows if (pair := message_text(m))]
            if not messages:
                continue
            title = thread.get("title") or thread.get("name") or messages[0][1]
            title = re.sub(r"\s+", " ", title.replace("\x00", "")).strip() or "导入的对话"
            started = timestamp(thread.get("create_time") or thread.get("created_at"))
            record = Thread(title[:4096], platform, messages, started)
            record.digest  # Validate Unicode before beginning a transaction.
            result.append(record)
        if not result:
            raise ValueError
        return result
    except (
        TypeError,
        ValueError,
        AttributeError,
        BadZipFile,
        zlib.error,
        KeyError,
        RecursionError,
        RuntimeError,
        OSError,
        EOFError,
    ) as exc:
        raise HTTPException(422, "未找到有效会话，请检查压缩包、消息和活动分支") from exc


def write_messages(session, conversation_id, messages, base, source, evidence=None):
    for i, (role, content) in enumerate(messages):
        session.add(
            Message(
                conversation_id=conversation_id,
                role=role,
                content=content,
                created_at=base + timedelta(microseconds=i),
                metadata_={
                    "origin": source,
                    "last_imported": i == len(messages) - 1,
                    **({"citations": evidence[i]} if evidence and evidence[i] else {}),
                },
            )
        )


async def known_digests(session: AsyncSession, user_id: UUID, threads: list[Thread]) -> set[str]:
    return set(
        await session.scalars(
            select(Conversation.metadata_["import_digest"].astext).where(
                Conversation.user_id == user_id,
                Conversation.metadata_["import_digest"].astext.in_([t.digest for t in threads]),
            )
        )
    )


async def preview_threads(session: AsyncSession, user_id: UUID, threads: list[Thread]) -> dict:
    """Identify duplicates within this file and this account without persisting the upload."""
    seen = await known_digests(session, user_id, threads)
    stamp = sha256(user_id.bytes)
    rows = []
    for index, thread in enumerate(threads):
        duplicate = thread.digest in seen
        seen.add(thread.digest)
        started = thread.started.isoformat() if thread.started else None
        stamp.update(f"{thread.digest}:{started}:{duplicate}\n".encode())
        rows.append(
            {
                "index": index,
                "title": thread.title[:200],
                "platform": thread.platform,
                "started": started,
                "count": len(thread.messages),
                "duplicate": duplicate,
            }
        )
    return {"stamp": stamp.hexdigest(), "items": rows}


async def import_threads(session: AsyncSession, user_id: UUID, threads: list[Thread]) -> dict:
    prior = await known_digests(session, user_id, threads)
    pending = []
    for thread in threads:
        digest = thread.digest
        if digest in prior:
            continue
        prior.add(digest)
        stamp = thread.started or utc_now()
        archive = Conversation(
            user_id=user_id,
            title=thread.title[:200],
            created_at=stamp,
            updated_at=stamp,
            metadata_={
                "import_digest": digest,
                "platform": thread.platform,
                "original_title": thread.title,
                "imported_at": utc_now().isoformat(),
            },
        )
        pending.append((archive, thread))
    session.add_all([archive for archive, _ in pending])
    await session.flush()
    created = []
    for archive, thread in pending:
        write_messages(session, archive.id, thread.messages, archive.created_at, thread.platform)
        created.append(str(archive.id))
    return {"created": created, "skipped": len(threads) - len(created)}


async def fork(
    session: AsyncSession,
    user_id: UUID,
    cid: UUID,
    message_id: UUID | None,
    answer_index: int | None,
) -> Conversation:
    original = await owned(session, Conversation, user_id, cid)
    rows = await session.scalars(
        select(Message)
        .where(
            Message.conversation_id == cid,
            Message.content != "",
            Message.role.in_(("user", "assistant")),
        )
        .order_by(Message.created_at, Message.id)
    )
    metadata = original.metadata_ or {}
    options = metadata.get("last_workspace")
    if metadata.get("import_digest"):
        # An imported archive should not implicitly query unrelated personal projects.
        options = WorkspaceOptions(
            scope=MemoryScope(mode="conversation"),
            recall_earlier=True,
            summaries_enabled=False,
        ).model_dump(mode="json")
    selected = None
    messages, evidence = [], []
    found = message_id is None
    for m in rows:
        text = m.content
        # A fork from an older exchange should not silently adopt a later model/persona.
        fields = m.metadata_ or {}
        snapshot = fields.get("workspace") or {}
        if m.role == "assistant" and snapshot.get("options"):
            options = snapshot["options"]
        evidence.append(fields.get("citations") if m.role == "assistant" else None)
        if message_id == m.id:
            if answer_index is not None:
                answers = (m.metadata_ or {}).get("answers", [])
                if answer_index >= len(answers) or not answers[answer_index].get("content"):
                    raise HTTPException(422, "请选择有效的回答")
                selected = answers[answer_index]
                text = selected["content"]
            found = True
        messages.append((m.role, text))
        if message_id == m.id:
            break
    if not found or not messages:
        raise HTTPException(404, "找不到可继续的消息")
    if answer_index is not None and not message_id:
        raise HTTPException(422, "缺少回答来源")
    if options:
        options = {**options, "remember": False}
        if selected and selected.get("id"):
            options["model_ids"] = [selected["id"]]
    label = f"分支 · {selected['name']} · " if selected and selected.get("name") else "分支 · "
    title = original.title if metadata.get("import_digest") else label + original.title
    stamp = utc_now()
    copy = Conversation(
        user_id=user_id,
        title=title[:200],
        created_at=stamp,
        metadata_={
            "fork_from": str(cid),
            "platform": "AgentDemo",
            "memory_scope": options["scope"]
            if options and "scope" in options
            else metadata.get("memory_scope"),
            "last_workspace": options,
        },
    )
    session.add(copy)
    await session.flush()
    # Only visible text and read-only evidence. No approvals, tool records or model instructions.
    write_messages(
        session,
        copy.id,
        messages,
        stamp - timedelta(microseconds=len(messages)),
        metadata.get("platform", "AgentDemo"),
        evidence=evidence,
    )
    return copy
