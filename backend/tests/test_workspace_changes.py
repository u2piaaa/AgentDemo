from uuid import uuid4

from app.services.workspace_changes import ChangeMiddleware, WorkspaceChanges, area_for


def test_journal_no_lost_other_view_writes_when_interleaved_or_evicted():
    changes = WorkspaceChanges(owners=1, events=3)
    user, left, right = uuid4(), uuid4().hex, uuid4().hex
    start = changes.check(user, left, None)["cursor"]
    changes.mark(user, right, "library")
    changes.mark(user, left, "chats")
    state = changes.check(user, left, start)
    assert state["library"] and not state["chats"]
    changes.mark(user, left, "library")
    assert changes.check(user, left, start)["chats"]
    changes.check(uuid4(), right, None)
    cold = changes.check(user, right, state["cursor"])
    assert cold["library"] and cold["chats"]


async def test_middleware_waits_for_final_sse_frame_and_only_observes_authenticated_writes():
    user = uuid4()
    changes = WorkspaceChanges()
    start = changes.check(user, None, None)["cursor"]
    frames = []
    events = [
        {"type": "http.response.start", "status": 200, "headers": []},
        {"type": "http.response.body", "body": b"event: token\n\n", "more_body": True},
        {"type": "http.response.body", "body": b"event: done\n\n"},
    ]

    async def app(scope, receive, send):
        for event in events:
            assert changes.check(user, None, start)["cursor"] == start
            await send(event)

    async def record(event):
        frames.append(event)

    middleware = ChangeMiddleware(app, changes)
    scope = {"type": "http", "path": "/api/conversations/chat/stream", "headers": [], "method": "POST"}
    await middleware(scope, None, record)
    assert changes.check(user, None, start)["cursor"] == start
    frames.clear()
    await middleware({**scope, "state": {"workspace_actor": user}}, None, record)
    assert frames == events
    assert changes.check(user, None, start)["chats"]


def test_change_types():
    assert area_for("/api/workspace/passages") is None
    assert area_for("/api/workspace/items") == "library"
    assert area_for("/api/workspace/history/import") == "all"
    assert area_for("/api/auth/login") is None
