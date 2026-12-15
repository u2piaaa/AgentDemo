import pytest
from datetime import timedelta
from app.models.base import utc_now
from app.models import Conversation, Message

pytestmark = pytest.mark.integration


async def fixture(ws):
    async with ws.sessions() as session:
        chats = [Conversation(user_id=ws.owner, title=label) for label in ["first", "second"]]
        session.add_all(chats)
        await session.flush()
        now = utc_now()
        rows = [
            Message(
                conversation_id=chats[0].id,
                role="user" if i % 2 == 0 else "assistant",
                created_at=now + timedelta(seconds=i),
                content=f"Statement {i}.",
            )
            for i in range(24)
        ]
        rows[-1].metadata_ = {
            "tool_calls": [{"arguments": {"hidden": "trace-only"}}],
            "answers": [
                {"name": "Main", "primary": True, "content": rows[-1].content},
                {"name": "Aster", "content": "Alternative decision."},
                {"name": "Offline", "error": "failed", "content": ""},
            ],
        }
        other = Message(conversation_id=chats[1].id, role="user", content="Separate.")
        session.add_all([*rows, other])
        session.add(
            Message(
                conversation_id=chats[0].id,
                role="system",
                content="Hidden",
                created_at=now + timedelta(seconds=21),
            )
        )
        await session.commit()
        return str(chats[0].id), [str(m.id) for m in rows], str(other.id)


async def test_contiguous_clips_are_owned_unambiguous_and_bounded(ws):
    c = ws.client
    cid, ids, other = await fixture(ws)
    path = f"bookmarks/{ids[-1]}/context"
    data = {
        "title": "Review",
        "message_id": ids[-1],
        "first_message_id": ids[-4],
        "answer_index": 1,
    }
    ws.uid = ws.other
    assert (await c.get(path)).status_code == 404
    assert (await c.post("bookmarks", json=data)).status_code == 404
    ws.uid = ws.owner
    preview = (await c.get(path)).json()
    assert [m["id"] for m in preview["messages"]] == ids[-20:]
    assert [r["name"] for r in preview["answers"]] == ["Main", "Aster"]
    assert "trace-only" not in str(preview)
    search = (await c.get("history", params={"q": "alternative decision"})).json()
    assert search["total"] == 1 and "Alternative" in search["items"][0]["snippet"]
    assert (await c.get("history", params={"q": "trace-only"})).json()["total"] == 0
    for invalid in [
        {"first_message_id": other},
        {"first_message_id": ids[0]},
        {"answer_index": 2},
        {"message_id": ids[-2], "answer_index": 0},
    ]:
        assert (await c.post("bookmarks", json={**data, **invalid})).status_code == 422
    created = await c.post("bookmarks", json=data)
    assert created.status_code == 201, created.text
    item = created.json()
    assert item["first_message_id"] == ids[-4] and item["answer_index"] == 1
    content = (await c.get("items/" + item["id"])).json()["content"]
    assert "Alternative decision." in content and "Aster" in content and "Statement 20." in content
    assert all(s not in content for s in ["Hidden", "Statement 19.", "Statement 23.", "trace-only"])
    assert (await c.post("bookmarks", json=data)).status_code == 409
    # Same end message, different range or variant. Canonicalize the primary answer.
    assert (await c.post("bookmarks", json={**data, "answer_index": 0})).status_code == 201
    assert (await c.post("bookmarks", json={**data, "answer_index": None})).status_code == 409
    assert (await c.post("bookmarks", json={**data, "first_message_id": None})).status_code == 201
    assert (await c.get("items")).json()["total"] == 3
    thread = (await c.get("history", params={"thread_id": cid})).json()
    assert thread["total"] == 1 and thread["items"][0]["id"] == cid
    assert (await c.delete("http://fixture/api/conversations/" + cid)).status_code == 204
    assert (await c.get("items")).json()["total"] == 0
