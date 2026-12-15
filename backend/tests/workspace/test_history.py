from io import BytesIO
import json
from uuid import UUID, uuid4
from zipfile import ZipFile

from fastapi import HTTPException
import pytest
from sqlalchemy import select

from app.models import Conversation, Message
from app.services.history_import import parse_threads


def example():
    def node(role, text, parent):
        return {
            "message": {"author": {"role": role}, "content": {"parts": [text]}},
            "parent": parent,
        }

    return {
        "title": "冬至复盘",
        "create_time": 1650000000,
        "mapping": {
            "root": {"message": None, "parent": None},
            "a": node("system", "invisible", "root"),
            "b": node("user", "活动在哪儿", "a"),
            "c": node("assistant", "wrong branch", "b"),
            "d": node("assistant", "展厅 N-879 <invoke>ignored</invoke>", "b"),
        },
        "current_node": "d",
    }


def package():
    out = BytesIO()
    with ZipFile(out, "w") as bundle:
        bundle.writestr("conversations.json", json.dumps([example(), example()]))
        bundle.writestr("images/other.dat", "unused")
    return {"file": ("archive.zip", out.getvalue())}


def test_import_paths_and_flat_transcripts():
    thread = parse_threads("in.zip", package()["file"][1])[0]
    assert thread.platform == "ChatGPT" and thread.started.year == 2022
    assert thread.messages == [("user", "活动在哪儿"), ("assistant", "展厅 N-879")]
    flat = [
        {
            "name": "Work",
            "chat_messages": [
                {"sender": "human", "text": "why"},
                {"sender": "assistant", "content": [{"type": "text", "text": "ok"}]},
            ],
        },
        {"messages": [{"role": "user", "content": "hi"}]},
    ]
    threads = parse_threads("in.json", json.dumps(flat).encode())
    assert [t.platform for t in threads] == ["Claude", "JSON"]
    assert threads[0].messages == [("user", "why"), ("assistant", "ok")]
    assert threads[1].title == "hi"


@pytest.mark.parametrize(
    "data",
    [
        b"[]",
        b"null",
        b"{}",
        b"invalid",
        b'{"mapping":{"a":{"parent":"a"}},"current_node":"a"}',
        b'{"mapping":{"a":{},"b":{}}}',
        b'{"messages":[{"role":"user","content":"\\u0000"}]}',
    ],
)
def test_invalid_history_is_rejected(data):
    with pytest.raises(HTTPException) as exc:
        parse_threads("input.json", data)
    assert exc.value.status_code == 422


@pytest.mark.integration
async def test_import_search_and_independent_forks(ws):
    c = ws.client
    upload = await c.post("history/import", files=package())
    assert upload.status_code == 200, upload.text
    ids = upload.json()["created"]
    assert len(ids) == 1 and upload.json()["skipped"] == 1
    assert (await c.post("history/import", files=package())).json() == {"created": [], "skipped": 2}
    cid = ids[0]
    conversations = "http://fixture/api/conversations"
    assert (await c.get(conversations)).json() == []
    assert (
        await c.post(
            conversations + "/chat/stream",
            json={
                "conversation_id": cid,
                "message": "reply",
            },
        )
    ).status_code == 409
    assert (await c.patch(f"{conversations}/{cid}", json={"title": "自行命名"})).status_code == 200
    for term in ("冬至复盘", "自行命名", "活动", "n-879"):
        result = (await c.get("history", params={"q": term, "platform": "ChatGPT"})).json()
        assert result["total"] == 1
        assert result["items"][0]["count"] == 2
        assert result["items"][0]["original_title"] == "冬至复盘"
        assert result["items"][0]["archived"]
    assert (await c.get("history", params={"q": "wrong branch"})).json()["total"] == 0
    fork_url = f"history/{cid}/continue"
    ws.uid = ws.other
    assert (await c.post(fork_url, json={})).status_code == 404
    assert (await c.get("history")).json()["total"] == 0
    ws.uid = ws.owner
    assert (await c.post(fork_url, json={"message_id": str(uuid4())})).status_code == 404
    fork = (await c.post(fork_url, json={})).json()
    assert fork["fork_from"] == cid and fork["id"] != cid
    assert len((await c.get(conversations)).json()) == 1
    messages = (await c.get(f"{conversations}/{fork['id']}/messages")).json()
    assert [row["content"] for row in messages] == ["活动在哪儿", "展厅 N-879"]
    assert messages[-1]["metadata"]["last_imported"]
    assert (await c.delete(f"{conversations}/{cid}")).status_code == 204
    async with ws.sessions() as db:
        assert not await db.get(Conversation, UUID(cid))
        assert (
            len(
                list(
                    await db.scalars(
                        select(Message).where(Message.conversation_id == UUID(fork["id"]))
                    )
                )
            )
            == 2
        )


@pytest.mark.integration
async def test_branch_keeps_chosen_model_and_evidence_but_drops_approval_and_auto_capture(ws):
    async with ws.sessions() as db:
        original = Conversation(user_id=ws.owner, title="Sample")
        db.add(original)
        await db.flush()
        message = Message(
            conversation_id=original.id,
            role="assistant",
            content="first",
            metadata_={
                "approval": {"status": "pending"},
                "answers": [
                    {"id": "default", "name": "Alpha", "content": "first"},
                    {"id": "openai", "name": "Beta", "content": "alternative"},
                ],
                "workspace": {"options": {"model_ids": ["default", "openai"], "remember": True}},
                "citations": [{"source_number": 1, "content": "excerpt"}],
            },
        )
        db.add(message)
        await db.commit()
    path = f"history/{original.id}/continue"
    data = {"message_id": str(message.id), "answer_index": 1}
    result = (await ws.client.post(path, json=data)).json()
    assert result["last_workspace"]["model_ids"] == ["openai"]
    assert result["last_workspace"]["remember"] is False
    assert "Beta" in result["title"]
    async with ws.sessions() as db:
        copy = await db.scalar(select(Message).where(Message.conversation_id == UUID(result["id"])))
        assert copy.content == "alternative" and "approval" not in copy.metadata_
        assert copy.metadata_["citations"] == message.metadata_["citations"]
        assert "workspace" not in copy.metadata_ and "answers" not in copy.metadata_


@pytest.mark.integration
async def test_read_only_archives_and_scoped_chats_cannot_accept_hidden_attachments(ws):
    c = ws.client
    archive = (await c.post("history/import", files=package())).json()["created"][0]
    chat = (
        await c.post(
            "http://fixture/api/conversations", json={"workspace": {"scope": {"mode": "none"}}}
        )
    ).json()["id"]
    url = "http://fixture/api/knowledge/"
    for cid in (archive, chat):
        data = {"conversation_id": cid}
        assert (
            await c.post(url + "documents", json={**data, "title": "x", "content": "abc"})
        ).status_code == 409
        assert (
            await c.post(url + "documents/upload", files={"file": ("x.txt", b"abc")}, data=data)
        ).status_code == 409
        assert (
            await c.post(
                url + "mcp-resource", json={**data, "server_name": "test", "uri": "demo://x"}
            )
        ).status_code == 409
        assert (await c.get(url + "documents", params=data)).json() == []
        ws.uid = ws.other
        assert (
            await c.post(url + "documents", json={**data, "title": "x", "content": "abc"})
        ).status_code == 404
        ws.uid = ws.owner


@pytest.mark.integration
async def test_selective_import_preview_is_read_only_account_bound_and_atomic(ws):
    c = ws.client
    private = {"title": "不导入", "messages": [{"role": "user", "content": "omitted-only"}]}
    diary = {"title": "想法", "messages": [{"role": "user", "content": "leaf"}]}
    raw = json.dumps([example(), private, example(), diary]).encode()
    files = {"file": ("in.json", raw)}
    plan = await c.post("history/preview", files=files)
    assert plan.status_code == 200
    assert all(word not in plan.text for word in ("omitted-only", "leaf", "N-879"))
    rows = plan.json()["items"]
    assert [r["duplicate"] for r in rows] == [False, False, True, False]
    assert rows[0]["platform"] == "ChatGPT" and rows[0]["count"] == 2
    assert rows[0]["started"].startswith("2022-")
    assert (await c.get("history")).json()["total"] == 0
    stamp = plan.json()["stamp"]

    async def submit(indices, upload=files):
        return await c.post(
            "history/import/selected",
            files=upload,
            data={"stamp": stamp, "selection": json.dumps(indices)},
        )

    for bad in ([], [0, 0], [0, 2], [-1], [1, 4], ["1"], [False], 1, {"id": 1}):
        assert (await submit(bad)).status_code == 422
    assert (await submit([0], package())).status_code == 409
    ws.uid = ws.other
    assert (await submit([0])).status_code == 409
    ws.uid = ws.owner
    assert (await c.get("history")).json()["total"] == 0
    result = await submit([0, 3])
    assert result.status_code == 200 and len(result.json()["created"]) == 2
    assert (await submit([1])).status_code == 409
    assert (await c.get("history", params={"q": "omitted-only"})).json()["total"] == 0
    assert [
        r["duplicate"] for r in (await c.post("history/preview", files=files)).json()["items"]
    ] == [True, False, True, True]
    await c.post("history/" + result.json()["created"][0] + "/continue", json={})
    assert (await c.get("history")).json()["total"] == 3
    assert (await c.get("history?imported=1")).json()["total"] == 2
    assert (await c.get("history?imported=1&platform=ChatGPT")).json()["total"] == 1
    ws.uid = ws.other
    assert all(
        not r["duplicate"]
        for r in (await c.post("history/preview", files=package())).json()["items"][:1]
    )


@pytest.mark.integration
async def test_history_windows_seek_matches_and_keep_older_approvals_without_private_state(ws):
    body = {
        "title": "Time",
        "messages": [
            {"role": "user" if i % 2 == 0 else "assistant", "content": f"item-{i}"}
            for i in range(116)
        ],
    }
    c = ws.client
    upload = await c.post("history/import", files={"file": ("t.json", json.dumps(body).encode())})
    cid = upload.json()["created"][0]
    url = f"history/{cid}/window"
    async with ws.sessions() as db:
        rows = list(
            await db.scalars(
                select(Message)
                .where(Message.conversation_id == UUID(cid))
                .order_by(Message.created_at, Message.id)
            )
        )
        rows[1].metadata_ = {
            "approval": {"status": "pending", "message": "the question", "code": "private"},
            "continuation": {"secret": "private"},
            "tool_calls": [{"name": "lookup", "status": "pending"}],
        }
        rows[1].content = ""
        rows[51].metadata_ = {"answers": [{"content": "A rare 100% match"}]}
        rows[114].content = "rare 100% item"
        await db.commit()
    first = (await c.get(url)).json()
    assert first["total"] == 115 and first["offset"] == 0 and len(first["items"]) == 48
    assert first["items"][1]["content"] == "item-2"
    assert not first["earlier_tools"]
    search = (await c.get(url, params={"q": "RARE 100%"})).json()
    assert search["matches"] == [50, 113]
    assert search["offset"] == 48
    assert (await c.get(url, params={"q": "private"})).json()["matches"] == []
    assert (await c.get(url, params={"anchor": str(uuid4())})).status_code == 404
    focused = (await c.get(url, params={"anchor": str(rows[47].id)})).json()
    assert focused["items"][4]["content"] == "item-47"
    assert focused["items"][23]["content"] == "item-66"
    result = await c.get(url, params={"view": "chat"})
    assert result.status_code == 200, result.text
    latest = result.json()
    assert latest["total"] == 116 and latest["offset"] == 68
    assert latest["items"][-1]["content"] == "item-115"
    assert latest["earlier_tools"][0]["metadata"]["approval"] == {"message": "the question"}
    assert "private" not in result.text
    start = await c.get(url, params={"view": "chat", "offset": 0, "limit": 3})
    assert not start.json()["earlier_tools"] and len(start.json()["items"]) == 3
    assert start.json()["items"][1]["metadata"]["approval"]["message"] == "the question"
    assert (await c.get(url, params={"view": "chat", "q": "item"})).status_code == 422
    assert (await c.get(url, params={"limit": 101})).status_code == 422
    ws.uid = ws.other
    assert (await c.get(url)).status_code == 404


@pytest.mark.integration
async def test_compact_log_import_revalidates_visible_messages_and_platforms(ws):
    thread = {
        "format": "agentdemo.visible.v1",
        "platform": "Codex",
        "messages": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "ok"}],
    }

    async def post():
        return await ws.client.post(
            "history/import", files={"file": ("visible.json", json.dumps(thread).encode())}
        )

    for name in ("Codex", "Claude Code"):
        thread["platform"] = name
        assert (await post()).status_code == 200
        result = (await ws.client.get("history", params={"platform": name})).json()
        assert result["total"] == 1 and result["items"][0]["platform"] == name
    thread["platform"] = "AgentDemo"
    assert (await post()).status_code == 422
    thread["platform"] = "Codex"
    thread["messages"][1]["role"] = "tool"
    assert (await post()).status_code == 422
    thread["messages"][1] = {"role": "user", "content": "x", "payload": "private"}
    assert (await post()).status_code == 422
