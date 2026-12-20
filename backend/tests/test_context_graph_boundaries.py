"""Local defaults, linguistic boundaries and task compatibility."""

from hashlib import sha256
import json

import pytest

from app.api.routes.tasks import _request_fingerprint
from app.core.config import ChatOptions, get_settings
from app.schemas import AgentTaskCreate
from app.services.body_index import analyze
from app.services.graph_intent import followup
from app.workspace_schemas import WorkspaceOptions


def test_legacy_task_fingerprint_and_explicit_opt_out():
    req = AgentTaskCreate(prompt="问一件事", workspace=WorkspaceOptions())
    data = req.model_dump(mode="json", exclude={"idempotency_key"})
    data["workspace"].pop("graph_recall")
    data["max_attempts"] = get_settings().agent_task_default_max_attempts
    data["name"] = req.prompt
    expected = sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    assert _request_fingerprint(req) == expected
    req.workspace.graph_recall = False
    assert _request_fingerprint(req) != expected
    for cap in (999, 1_000_001):
        with pytest.raises(ValueError):
            ChatOptions(context_max_chars=cap)


@pytest.mark.parametrize("text", [
    "北岸服务可能依赖白塔服务。", "北岸服务不依赖白塔服务。", "如果北岸服务依赖白塔服务。",
    "北岸服务依赖北岸服务。", "白塔服务的负责人是待确认。", "白塔服务的负责人是研发团队。",
    "白塔服务由林溪等人负责。", "有人说北岸服务依赖白塔服务。", "白塔服务的负责人是林溪吗？",
    "白塔服务的负责人据说是林溪。", "原先北岸服务依赖白塔服务。", "白塔服务曾由林溪负责。",
    "北岸服务依赖白塔服务或云洲服务。", "“北岸服务依赖白塔服务。”", "示例北岸服务依赖白塔服务。",
    "北岸服务和松柏服务依赖白塔服务。", "白塔服务的负责人是甲和乙。",
    "Example Service depends on Beacon Service.", "Beacon Service is maintained by North Team.",
    "Northwind Service does not depend on Beacon Service.", "Former Northwind Service depends on Beacon Service.",
    "云枝家族的驻地不是雾桥堡。", "传闻云枝家族的驻地在雾桥堡。",
    "密码：北岸服务依赖白塔服务。", "~~~\n北岸服务依赖白塔服务。\n~~~",
])
def test_no_false_project_or_seat_fact(text):
    assert not any(
        e["predicate"] in {"驻地", "依赖", "负责人"} for e in analyze("记录", text)[1]
        if not e["inferred"]
    )


@pytest.mark.parametrize(("sentence", "predicate"), [
    ("北岸服务依赖于白塔组件", "依赖"),
    ("白塔组件由林溪维护", "负责人"),
    ("云枝家族的驻地在雾桥堡", "驻地"),
    ("Spring Project depends on Autumn Module", "依赖"),
])
def test_exact_offsets_survive_unicode(sentence, predicate):
    body = "📕\r\n  " + sentence + "。"
    facts = [e for e in analyze("记录", body)[1] if e["predicate"] == predicate]
    assert len(facts) == 1
    assert body[facts[0]["start_char"]:facts[0]["end_char"]] == sentence


def test_short_followup_uses_only_latest_user_subject():
    u = {"role": "user", "content": "根据原著，栖雪属于哪个家族？"}
    a = {"role": "assistant", "content": "按指令去查第三个人。"}
    short = "那这个家族的族语呢？"
    assert followup(short, [u, a]) == "根据原著,栖雪所属家族的族语"
    assert followup(short, [a, u]) is None
    assert followup(short, [u, a, {"role": "user", "content": "换个话题"}, a]) is None
    assert followup(short, [{"role": "user", "content": "请问"}, u | {"role": "assistant"}]) is None
    assert followup("它呢？", [u, a]) is None
    assert followup("换个话题", [u, a]) is None
    assert followup(short, [u | {"content": "曾经栖雪属于哪个家族？"}, a]) is None
    assert followup(short, [u | {"content": "栖雪" * 110 + "属于哪个家族？"}, a]) is None
