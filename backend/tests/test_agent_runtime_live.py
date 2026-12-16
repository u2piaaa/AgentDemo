import json
from uuid import UUID, uuid4

import pytest

from app.agent.runtime import AgentRuntime
from app.core.config import get_settings
from app.models.conversation import Conversation, Message
from app.schemas import ChatRequest


class EmptyResult:
    def scalar_one_or_none(self):
        return None

    def all(self) -> list:
        return []

    def scalars(self):
        return self


class FakeSession:
    def __init__(self) -> None:
        self.items = []
        self.commit_count = 0

    async def get(self, model, item_id):
        return None

    def add(self, item) -> None:
        self.items.append(item)

    async def flush(self) -> None:
        for item in self.items:
            if isinstance(item, Conversation) and item.id is None:
                item.id = uuid4()

    async def rollback(self) -> None:
        # The simulated summary lookup never acquires a lock on a conversation.
        pass

    async def commit(self) -> None:
        self.commit_count += 1
        return None

    async def execute(self, statement):
        return EmptyResult()


@pytest.mark.asyncio
@pytest.mark.live
async def test_agent_runtime_streams_live_reply() -> None:
    settings = get_settings()
    if not settings.primary.enabled:
        pytest.skip("No primary chat service is configured")
    session = FakeSession()
    runtime = AgentRuntime(session=session, plugin_registry=None)  # type: ignore[arg-type]

    events = []
    async for event in runtime.stream(ChatRequest(message="Reply with exactly: agent ok")):
        events.append(event)
        if event["event"] == "done":
            break

    assert events[-1]["event"] == "done"
    reply = "".join(json.loads(e["data"])["text"] for e in events if e["event"] == "token")
    assert reply.strip()
    conversation_id = UUID(json.loads(events[-1]["data"])["conversation_id"])
    saved = [m for m in session.items if isinstance(m, Message) and m.role == "assistant"]
    assert len(saved) == 1 and saved[0].conversation_id == conversation_id
    assert saved[0].content.strip() == reply.strip()


class ScalarResult:
    def __init__(self, items: list) -> None:
        self.items = items

    def all(self) -> list:
        return self.items

    def scalars(self):
        return self


class HistorySession(FakeSession):
    def __init__(self, history: list[Message]) -> None:
        super().__init__()
        self.history = history

    async def execute(self, statement):
        return ScalarResult(self.history)


@pytest.mark.asyncio
async def test_agent_runtime_loads_recent_history_before_current_message() -> None:
    conversation = Conversation(id=uuid4(), title="Memory")
    history = [
        Message(conversation_id=conversation.id, role="assistant", content="Nice to meet you, Lin."),
        Message(conversation_id=conversation.id, role="user", content="My name is Lin."),
    ]
    session = HistorySession(history)
    runtime = AgentRuntime(session=session, plugin_registry=None)  # type: ignore[arg-type]

    loaded_history = await runtime._load_recent_history(conversation.id)

    assert loaded_history == [
        {"role": "user", "content": "My name is Lin."},
        {"role": "assistant", "content": "Nice to meet you, Lin."},
    ]


@pytest.mark.asyncio
async def test_agent_runtime_auto_titles_new_empty_conversation() -> None:
    session = FakeSession()
    runtime = AgentRuntime(session=session, plugin_registry=None)  # type: ignore[arg-type]
    conversation = Conversation(id=uuid4(), title="New conversation")

    await runtime._auto_title_conversation(
        conversation,
        "请记住：我的项目代号叫 Aurora，首选数据库是 PostgreSQL。",
        history=[],
    )

    assert conversation.title == "我的项目代号叫 Aurora，首选数据库是 PostgreSQL"
    assert session.commit_count == 1


@pytest.mark.asyncio
async def test_agent_runtime_auto_title_keeps_custom_titles() -> None:
    session = FakeSession()
    runtime = AgentRuntime(session=session, plugin_registry=None)  # type: ignore[arg-type]
    conversation = Conversation(id=uuid4(), title="Custom title")

    await runtime._auto_title_conversation(conversation, "A new topic", history=[])

    assert conversation.title == "Custom title"
    assert session.commit_count == 0
