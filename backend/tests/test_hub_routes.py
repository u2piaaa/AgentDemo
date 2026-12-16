"""Representative capabilities discovered from remote or local MCP servers."""

import pytest

from app.agent.hub_routes import hub_request
from app.core.public_web import first_url, mentioned_urls
from app.evals.runner import _evaluate_plan


def tool(server, name, fields=None, *, required=None, description=None):
    spec = {
        "name": f"mcp.{server}.{name}", "provider": "mcp_server", "permission": "network",
        "server_name": server, "provider_tool_id": name, "requires_confirmation": True,
        "description": description,
    }
    if fields:
        spec["parameters"] = {
            "type": "object", "additionalProperties": False,
            "required": list(fields) if required is None else required,
            "properties": {key: {"type": kind} for key, kind in fields.items()},
        }
    return spec


async def plan(message, *tools):
    return await _evaluate_plan({
        "message": message,
        "tools": [
            {"name": "web_search", "permission": "network"},
            tool("fetch", "fetch"),
            *tools,
        ],
    })


DETAILS = tool("huggingface", "hub_repo_details", {
    "repo_ids": "array", "repo_type": "string", "include_readme": "boolean",
}, required=["repo_ids"])
JOBS = tool("huggingface", "jobs", description="Run a model_search or hub_repo_details job")
FIELDS = {"owner": "string", "repo": "string"}
FILE = tool("github", "get_file_contents", {
    **FIELDS, "path": "string", "ref": "string",
}, required=["owner", "repo", "path"])


@pytest.mark.parametrize(("message", "kind", "extras"), [
    ("Read https://huggingface.co/Qwen/Example", "model", {}),
    ("读 https://hf.co/datasets/Qwen/Example/tree/main，给我摘要", "dataset", {}),
    ("https://huggingface.co/spaces/Qwen/Example，请查看 README", "space", {"include_readme": True}),
    ("在 Hugging Face 上找 Qwen/Example 模型", "model", {}),
])
async def test_current_repo_schema_is_targeted_even_without_the_word_repo(message, kind, extras):
    result = await plan(message, JOBS, DETAILS)
    assert result["tool_name"] == DETAILS["name"]
    assert result["arguments"] == {"repo_ids": ["Qwen/Example"], "repo_type": kind, **extras}
    assert result["requires_confirmation"]


@pytest.mark.parametrize(("message", "name", "arguments"), [
    ("https://huggingface.co/docs/hub/en/home", "hf_doc_fetch",
     {"doc_url": "https://huggingface.co/docs/hub/en/home"}),
    ("https://huggingface.co/papers/2601.01555", "paper_search", {"query": "2601.01555"}),
    ("在 Hugging Face 上搜索测试数据集", "dataset_search", {"query": "测试数据集"}),
    ("在 Hugging Face 上找知识检索模型", "model_search", {"query": "知识检索模型"}),
    ("Search Hugging Face spaces for sound", "space_search", {"query": "sound"}),
    ("Read https://hf.co/MyGroup/Mini", "repo_details", {"repo_id": "MyGroup/Mini", "type": "model"}),
])
async def test_hf_tool_specific_shapes_and_singular_compatibility(message, name, arguments):
    target = tool("huggingface", name, {key: "string" for key in arguments})
    result = await plan(message, JOBS, target)
    assert result["tool_name"] == target["name"]
    assert result["arguments"] == arguments


@pytest.mark.parametrize("message", [
    "请在 Hugging Face 运行模型", "Help me manage a Hugging Face repo",
    "https://hf.co/Org/Name?access_token=placeholder", "https://hf.co/%2E%2E/x",
    "https://huggingface.co/blog/transformers", "https://huggingface.co/settings/tokens",
    "https://huggingface.co/Name%2fWrong/Repo",
])
async def test_never_guess_jobs_or_repositories_from_unrelated_strings(message):
    result = await plan(message, JOBS, DETAILS)
    assert result["no_tool"]


@pytest.mark.parametrize(("suffix", "name", "expected"), [
    ("issues/18", "issue_read", {"method": "get", "issue_number": 18}),
    ("pull/12", "pull_request_read", {"method": "get", "pullNumber": 12}),
    ("pull/12/files", "pull_request_read", {"method": "get_files", "pullNumber": 12}),
    ("pull/12/commits", "pull_request_read", {"method": "get_commits", "pullNumber": 12}),
    ("commit/ee75345", "get_commit", {"sha": "ee75345"}),
])
async def test_github_addressed_object_never_reads_a_repository_listing(suffix, name, expected):
    fields = {**FIELDS, **{k: "integer" if isinstance(v, int) else "string" for k, v in expected.items()}}
    target = tool("github", name, fields)
    message = f"请看 https://github.com/Org/Project/{suffix}，有何变化？"
    result = await plan(message, FILE, target)
    assert result["tool_name"] == target["name"]
    assert result["arguments"] == {"owner": "Org", "repo": "Project", **expected}
    assert result["requires_confirmation"]
    result = await plan(message, FILE)
    assert result["no_tool"] and result["stop_code"] == "unavailable"


@pytest.mark.parametrize("suffix", [
    "issues/0", "issues/abc", "pull/4/edit", "blob/main", "unknown",
    "blob/main/../demo", "tree/main/%2Ftmp", "commit/666", "settings/tokens",
])
async def test_invalid_address_never_widens_to_repository_or_generic_fetch(suffix):
    result = await plan(f"Read https://github.com/Org/Project/{suffix}", FILE)
    assert result["no_tool"] and result["stop_code"] == "invalid_target"


async def test_discovered_tool_with_unusable_schema_does_not_offer_unexecutable_approval():
    bad = tool("github", "get_file_contents", {**FIELDS, "path": "string"})
    result = await plan("https://github.com/Org/Project/blob/other/C.md", bad)
    assert result["no_tool"] and result["stop_code"] == "unavailable"
    other = {**DETAILS, "server_name": "other"}
    result = await plan("https://hf.co/test/model", other)
    assert result["no_tool"]


async def test_generic_first_link_is_not_replaced_by_an_unrelated_hub_mention():
    prompt = "读 https://example.com/Doc，再看 https://github.com/Org/Repo。"
    assert first_url(prompt) == "https://example.com/Doc"
    assert mentioned_urls(prompt) == {"https://example.com/Doc", "https://github.com/Org/Repo"}
    assert not hub_request(prompt, first_url(prompt))
    assert (await plan(prompt, FILE))["tool_name"] == "mcp.fetch.fetch"
