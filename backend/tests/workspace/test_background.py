from uuid import UUID

import pytest

from app.core.config import get_settings
from app.models import Conversation, Task, TaskSchedule
from app.services.agent_task_runner import AgentTaskRunner
from app.services.model_gateway import ModelGateway

pytestmark = pytest.mark.integration
API = "http://fixture/api/"


async def test_queued_and_scheduled_turns_pin_selection_and_do_not_reconfigure_chat(
    ws, monkeypatch
):
    client = ws.client
    model_calls = []

    async def reply(self, **kwargs):
        model_calls.append(kwargs)
        yield "model result"

    monkeypatch.setattr(get_settings(), "llm_api_key_required", False)
    monkeypatch.setattr(get_settings(), "llm_base_url", "http://127.0.0.1:9000/v1")
    monkeypatch.setattr(get_settings(), "llm_chat_model", "chat")
    monkeypatch.setattr(ModelGateway, "stream_reply", reply)
    sid = (await client.post("spaces", json={"name": "报告"})).json()["id"]
    await client.post("items", json={"title": "报告", "content": "复盘 XT-512", "space_ids": [sid]})
    remote = {"scope": {"mode": "spaces", "space_ids": [sid]}, "model_ids": ["default"]}
    local = {**remote, "model_ids": ["local"]}
    cid = (await client.post(API + "conversations", json={"workspace": remote})).json()["id"]
    task_url = API + "tasks/agent"
    schedule_url = API + "task-schedules"
    params = {"conversation_id": cid, "prompt": "复盘", "workspace": local}
    key = "task-session-test-key"
    task = await client.post(task_url, json={**params, "idempotency_key": key})
    assert task.status_code == 202, task.text
    assert task.json()["input"]["workspace"]["options"]["model_ids"] == ["local"]
    repeated = await client.post(
        task_url, json={**params, "workspace": remote, "idempotency_key": key}
    )
    assert repeated.status_code == 409
    schedule = await client.post(
        schedule_url, json={**params, "schedule_kind": "interval", "interval_minutes": 5}
    )
    assert schedule.status_code == 201, schedule.text
    schedule_id = schedule.json()["id"]
    scheduled = await client.post(f"{schedule_url}/{schedule_id}/run")
    assert scheduled.status_code == 202, scheduled.text
    assert scheduled.json()["input"]["workspace"] == schedule.json()["workspace"]
    runner = AgentTaskRunner(ws.sessions, None)
    for response in (task, scheduled):
        tid = UUID(response.json()["id"])
        await runner.run(tid)
        async with ws.sessions() as db:
            completed = await db.get(Task, tid)
            assert completed.status == "succeeded", completed.error
            assert "XT-512" in completed.result["answer"]
            conv = await db.get(Conversation, UUID(cid))
            assert conv.last_workspace["model_ids"] == ["default"]
    assert not model_calls

    # A changed project rule cannot grant an existing schedule new access.
    assert (
        await client.put("spaces/" + sid, json={"name": "新版", "keywords": ["扩大"]})
    ).is_success
    second = await client.post(f"{schedule_url}/{schedule_id}/run")
    tid = UUID(second.json()["id"])
    await runner.run(tid)
    async with ws.sessions() as db:
        invalid = await db.get(Task, tid)
        assert invalid.status == "failed" and invalid.attempt_count == 1
        assert "已变化" in invalid.error
    assert not model_calls

    assert (
        await client.post(task_url, json={**params, "workspace": {"scope": {"mode": "none"}}})
    ).status_code == 409
    queued = await client.post(task_url, json=params)
    assert queued.status_code == 202
    assert (await client.delete(API + "conversations/" + cid)).status_code == 204
    async with ws.sessions() as db:
        assert await db.get(TaskSchedule, UUID(schedule_id)) is None
        stopped = await db.get(Task, UUID(queued.json()["id"]))
        assert stopped.status == "cancelled" and stopped.conversation_id is None


async def test_remove_schedule_is_owner_only_and_does_not_remove_existing_task(ws):
    url = API + "task-schedules"
    schedule = await ws.client.post(
        url, json={"prompt": "演练", "schedule_kind": "interval", "interval_minutes": 2}
    )
    path = url + "/" + schedule.json()["id"]
    task = await ws.client.post(path + "/run")
    ws.uid = ws.other
    assert (await ws.client.delete(path)).status_code == 404
    ws.uid = ws.owner
    assert (await ws.client.delete(path)).status_code == 204
    assert (await ws.client.post(path + "/run")).status_code == 404
    async with ws.sessions() as db:
        assert (await db.get(Task, UUID(task.json()["id"]))).schedule_id is None


async def test_simultaneous_task_and_schedule_on_empty_conversation_bind_only_one_scope(ws):
    import asyncio

    c = ws.client
    cid = (await c.post(API + "conversations", json={"title": "shared"})).json()["id"]
    ids = [(await c.post("spaces", json={"name": name})).json()["id"] for name in ["甲", "乙"]]
    payloads = [
        {
            "conversation_id": cid,
            "prompt": "check",
            "workspace": {"scope": {"mode": "spaces", "space_ids": [sid]}, "model_ids": ["local"]},
        }
        for sid in ids
    ]
    responses = await asyncio.gather(
        c.post(API + "tasks/agent", json=payloads[0]),
        c.post(
            API + "task-schedules",
            json={**payloads[1], "schedule_kind": "interval", "interval_minutes": 5},
        ),
    )
    assert sorted(r.is_success for r in responses) == [False, True]
    winner = next(i for i, r in enumerate(responses) if r.is_success)
    assert responses[1 - winner].status_code == 409
    async with ws.sessions() as db:
        conversation = await db.get(Conversation, UUID(cid))
        assert conversation.memory_scope["space_ids"] == [ids[winner]]
    conflict = await c.post(
        API + "conversations/chat/stream",
        json={
            "conversation_id": cid,
            "message": "check",
            "workspace": payloads[1 - winner]["workspace"],
        },
    )
    assert conflict.status_code == 409
