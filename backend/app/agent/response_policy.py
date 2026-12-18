import json
import re

from app.agent.constants import MCP_FETCH_TOOL_NAME, WEB_SEARCH_TOOL_NAME
from app.agent.search_intent import asks_search_capability
from app.schemas import AgentExecutionState
from app.services.web_search import get_search_provider, search_rows

_DSML = r"(?:[|｜]*DSML[|｜]*\s*)?"
_TOOL_TAG = r"(?:tool[_▁]calls?|invoke|function_calls?|tool_use|tool_response)"
RAW_TOOL_PROTOCOL_RE = re.compile(
    rf"<\s*{_DSML}(?P<tag>{_TOOL_TAG})\b[^<>]*>.*?"
    rf"(?:<\s*/\s*{_DSML}(?P=tag)\s*>|$)",
    re.IGNORECASE | re.DOTALL,
)
PROTOCOL_TAG_RE = re.compile(
    rf"<\s*/?\s*[|｜]*(?:DSML|{_TOOL_TAG}(?:\b|[_▁]))|[|｜]DSML|\binvoke\s+name\s*=",
    re.IGNORECASE,
)

# The first possible control sequence fences off the rest of the stream.
# Before that point we only hold a possible split prefix across network chunks.
# Keep these starts in sync with PROTOCOL_TAG_RE. No browser rollback is needed.
_FENCE = re.compile(r"<|invoke|[|｜]DSML", re.IGNORECASE)
_PARTIAL = re.compile(r"(?:i|in|inv|invo|invok|[|｜](?:d|ds|dsm)?)\Z", re.IGNORECASE)


def visible_text(text: str) -> str:
    if not PROTOCOL_TAG_RE.search(text):
        return text
    cleaned = RAW_TOOL_PROTOCOL_RE.sub("", text)
    # Unknown, malformed or unclosed tags may carry arguments on later lines.
    remaining = PROTOCOL_TAG_RE.search(cleaned)
    return cleaned[:remaining.start()] if remaining else cleaned


class AnswerStream:
    """Release ordinary text immediately and defer suspicious markup until EOF."""

    def __init__(self):
        self._raw: list[str] = []
        self._hold = ""
        self._fenced = False
        self.sent = 0

    def push(self, part: str) -> str:
        self._raw.append(part)
        if self._fenced:
            return ""
        text = self._hold + part
        fence = _FENCE.search(text)
        self._fenced = fence is not None
        cut = fence or _PARTIAL.search(text)
        chunk = text[:cut.start()] if cut else text
        self._hold = text[len(chunk):]
        if not self.sent and not chunk.strip():
            self._hold = text
            return ""
        self.sent += len(chunk)
        return chunk

    def finish(self, sanitize) -> str:
        raw = "".join(self._raw)
        answer = sanitize(raw)
        if not answer.startswith(raw[:self.sent]):
            raise ValueError("Final text disagrees with visible stream prefix")
        return answer


class AgentResponsePolicy:
    """User-visible response safety, inventory answers, and degraded search output."""

    def _sanitize_model_answer(self, answer: str, state: AgentExecutionState) -> str:
        cleaned = visible_text(answer)
        if cleaned.strip() or cleaned == answer:
            return cleaned
        return self._fallback_answer_after_protocol_strip(state)

    def _contains_raw_tool_protocol(self, text: str) -> bool:
        return bool(PROTOCOL_TAG_RE.search(text))

    def _fallback_answer_after_protocol_strip(self, state: AgentExecutionState) -> str:
        tool_answer = self._successful_tool_fallback_answer(state)
        if tool_answer is not None and visible_text(tool_answer).strip():
            return visible_text(tool_answer)

        message = state.message
        lowered = message.lower()
        asks_project_capability = (
            "agentdemo" in lowered or "项目" in message or "能做什么" in message
        )
        if self._message_has_cjk(message) and asks_project_capability:
            return (
                "AgentDemo 可以通过聊天界面完成问答、计划执行和知识库检索，并把运行状态实时流式展示出来。"
                "它支持通过安全的工具执行链路调用本地工具、MCP 工具、网页抓取和联网搜索。"
                "前端还会展示计划、工具历史和最终回答，方便用户确认系统每一步做了什么。"
            )
        if self._message_has_cjk(message):
            return "我拦截了模型生成的内部工具调用标记。请换一种方式重试这个请求。"
        return "I blocked internal tool-call markup from the model response. Please retry the request."

    def _successful_tool_fallback_answer(self, state: AgentExecutionState) -> str | None:
        for tool_call in reversed(state.tool_calls):
            result = tool_call.get("result")
            if not isinstance(result, dict) or result.get("status") != "success":
                continue
            tool_name = str(tool_call.get("tool_name") or "tool")
            output = result.get("output")
            if tool_name == "read_file" and isinstance(output, dict):
                content = str(output.get("content") or "").strip()
                if not content:
                    continue
                path = str(output.get("path") or tool_call.get("arguments", {}).get("path") or "file")
                asks_first_line = "第一行" in state.message or bool(
                    re.search(r"\bfirst\s+line\b", state.message, re.IGNORECASE)
                )
                if asks_first_line:
                    first_line = next(
                        (line.strip() for line in content.splitlines() if line.strip()),
                        content,
                    )
                    if self._message_has_cjk(state.message):
                        return f"文件 `{path}` 的第一行是：{first_line}"
                    return f"The first line of `{path}` is: {first_line}"
                limited = self._limit_fallback_text(content)
                if self._message_has_cjk(state.message):
                    return f"已成功读取文件 `{path}`。可用内容如下：\n\n{limited}"
                return f"The file `{path}` was read successfully. Available content:\n\n{limited}"

            text = self._tool_output_text(output)
            if not text:
                continue
            limited = self._limit_fallback_text(text)
            if self._message_has_cjk(state.message):
                return f"工具 `{tool_name}` 已成功执行。可用结果如下：\n\n{limited}"
            return f"Tool `{tool_name}` completed successfully. Available result:\n\n{limited}"
        return None

    def _tool_output_text(self, value) -> str:
        if isinstance(value, str):
            return value.strip()
        if isinstance(value, list):
            return "\n".join(
                text for item in value if (text := self._tool_output_text(item))
            ).strip()
        if isinstance(value, dict):
            for key in ("text", "content"):
                text = self._tool_output_text(value.get(key))
                if text:
                    return text
            return json.dumps(value, ensure_ascii=False, default=str)
        if value is None:
            return ""
        return str(value).strip()

    def _limit_fallback_text(self, text: str, limit: int = 4000) -> str:
        return text if len(text) <= limit else f"{text[:limit]}…"

    def _tool_availability_answer(self, message: str) -> str | None:
        search = asks_search_capability(message)
        if (self.turn and not self.turn.tools) or self.max_tool_rounds == 0:
            return "本轮未启用工具，无法进行联网搜索。" if search else None
        lowered = message.lower()
        if not search and not self._requests_tool_inventory(lowered):
            return None
        tools = self._available_tools()
        if search:
            tool = next((tool for tool in tools if tool.manifest.name == WEB_SEARCH_TOOL_NAME), None)
            if not tool:
                return "当前未加载 `web_search` 工具，本次未发起联网请求。"
        else:
            if not tools:
                return "当前没有已加载的运行时工具。"
            tool = next((tool for tool in tools if self._tool_matches_message(tool, lowered)), None)
        if tool:
            answer = f"有，我已经加载了 `{tool.manifest.name}` 工具。用途：{tool.manifest.description}"
            if tool.manifest.name == WEB_SEARCH_TOOL_NAME:
                provider = get_search_provider(self.settings)
                if provider.problem:
                    answer += "。当前搜索服务尚未就绪，可在服务设置中选择提供方并检查连接。"
                elif provider.name == "mock":
                    answer += "。当前使用模拟数据，不会访问搜索引擎。"
                else:
                    answer += f"。当前配置为 {provider.name}，连接状态可在服务设置中测试。"
            return answer

        names = ", ".join(f"`{tool.manifest.name}`" for tool in tools[:24])
        suffix = f" 共 {len(tools)} 项，可在运行详情中搜索完整目录。" if len(tools) > 24 else ""
        return f"当前已加载的工具有：{names}。{suffix}"

    def _tool_failure_answer(self, state: AgentExecutionState) -> str | None:
        if not state.tool_calls:
            return None
        latest = state.tool_calls[-1]
        result = latest.get("result")
        if not isinstance(result, dict):
            return None
        status = str(result.get("status") or "")
        if status == "success":
            if latest["tool_name"] == WEB_SEARCH_TOOL_NAME and not search_rows(result.get("output")):
                return ("没有找到符合条件的公开来源。请调整查询词、时间范围或域名筛选后重试。"
                        if self._message_has_cjk(state.message)
                        else "No matching public sources. Try different terms, dates or domain filters.")
            return None
        if latest.get("provider") == "mcp_server" and not latest.get("search_enrichment"):
            if self._message_has_cjk(state.message):
                return "这次工具调用失败，未取得可用结果，因此暂时无法完成所请求的读取或总结。请查看工具历史中的错误信息，修复服务或更换来源后重试。"
            return ("The tool call failed and returned no usable result, so I cannot complete the requested "
                    "retrieval or summary. Check the error in tool history, then retry after fixing the "
                    "service or choosing another source.")
        if latest.get("tool_name") != WEB_SEARCH_TOOL_NAME:
            return None
        # Upstream diagnostics belong to the scrubbed tool history. Never
        # interpolate an arbitrary provider response into a saved answer.
        service = get_search_provider(self.settings)
        if self._message_has_cjk(state.message):
            guidance = (
                "请在「工作区设置 → 模型与外部服务」配置联网搜索。自行部署时检查 "
                "`WEB_SEARCH_PROVIDER`，按所选服务的要求填写地址和密钥。"
                if service.problem else
                "请在「工作区设置 → 模型与外部服务」测试搜索连接，并在工具历史中查看错误。"
            )
            return "我没能完成这次联网搜索，未取得可核实的来源，不会编造搜索结果。\n\n" + guidance
        guidance = (
            "Configure search in workspace settings. For self-hosted setups check "
            "`WEB_SEARCH_PROVIDER` and the selected service's endpoint and authentication."
            if service.problem else
            "Test the search connection in workspace settings and check the error in tool history."
        )
        return "I could not complete the web search. No sources were retrieved. " + guidance

    def _message_has_cjk(self, message: str) -> bool:
        return any("\u4e00" <= char <= "\u9fff" for char in message)

    def _search_results_fallback_answer(self, state: AgentExecutionState) -> str | None:
        search_call = self._latest_successful_web_search_call(state)
        if search_call is None:
            return None
        enrichment_calls = [
            item
            for item in state.tool_calls
            if item.get("tool_name") == MCP_FETCH_TOOL_NAME and item.get("search_enrichment")
        ]
        if not enrichment_calls or any(item.get("result", {}).get("approval_required") for item in enrichment_calls):
            return None
        if any(
            isinstance(item.get("result"), dict)
            and item["result"].get("status") == "success"
            for item in enrichment_calls
        ):
            return None
        result = search_call.get("result")
        if not isinstance(result, dict):
            return None
        output = result.get("output")
        results = search_rows(output)[:5]
        if not results:
            return None
        provider = "web_search"
        if isinstance(output, dict):
            provider = str(output.get("provider") or provider)
        lines: list[str] = []
        for index, item in enumerate(results, start=1):
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "Untitled").strip()
            snippet = str(item.get("snippet") or "").strip()
            url = str(item.get("url") or "").strip()
            if self._message_has_cjk(state.message):
                line = f"{index}. {title}"
                if snippet:
                    line += f"\n   摘要：{snippet}"
                if url:
                    line += f"\n   来源：{url}"
            else:
                line = f"{index}. {title}"
                if snippet:
                    line += f"\n   Summary: {snippet}"
                if url:
                    line += f"\n   Source: {url}"
            lines.append(line)
        if not lines:
            return None
        if self._message_has_cjk(state.message):
            return (
                f"{provider} 已返回搜索结果。这次未能读取网页正文，以下内容来自搜索摘要。\n\n"
                + "\n\n".join(lines)
                + "\n\n可在网页来源中核对链接，或稍后重试读取原文。"
            )
        return (
            f"The {provider} search succeeded, but every search-result page fetch failed. "
            "This fallback summary uses only titles, snippets and source URLs.\n\n"
            + "\n\n".join(lines)
            + "\n\nOpen a source to verify the page, or retry the fetch later."
        )

    def _latest_successful_web_search_call(self, state: AgentExecutionState) -> dict | None:
        for item in reversed(state.tool_calls):
            if item.get("tool_name") != WEB_SEARCH_TOOL_NAME:
                continue
            result = item.get("result")
            if isinstance(result, dict) and result.get("status") == "success":
                return item
        return None

    def _requests_tool_inventory(self, lowered_message: str) -> bool:
        english_patterns = (
            r"\b(?:what|which)\s+(?:runtime\s+)?tools?\b",
            r"\b(?:list|show|check)\s+(?:the\s+)?"
            r"(?:(?:available|installed|loaded|runtime)\s+)?tools?\b",
            r"\b(?:available|installed|loaded)\s+(?:runtime\s+)?tools?\b",
            r"\b(?:do|does)\s+(?:you|agentdemo|the\s+runtime|this\s+agent)"
            r".{0,40}\b(?:have|support)\b.{0,40}\btools?\b",
            r"\b(?:is|are)\s+[\w.:-]+\s+tools?\s+(?:available|installed|loaded)\b",
        )
        if any(re.search(pattern, lowered_message) for pattern in english_patterns):
            return True
        if "工具" not in lowered_message:
            # Only treat a bare name as a tool when the registry knows it.
            match = re.fullmatch(
                r"(?:do you (?:have|support) ([\w.:-]+)|is ([\w.:-]+) (?:available|installed|loaded))[?!.]*",
                lowered_message.strip(),
            )
            if not match:
                return False
            name = (match[1] or match[2]).rstrip(".")
            return bool(name) and any(
                name in {tool.manifest.name.lower(), (tool.provider_tool_id or "").lower()}
                for tool in self._available_tools()
            )
        chinese_patterns = (
            r"(?:有哪些|有什么|哪些|列出|列一下|展示|显示|查看|检查).{0,30}工具",
            r"工具.{0,12}(?:有哪些|有什么|哪些|列表|清单|是否可用|能否使用)",
            r"(?:有没有|有无|是否有|是否支持|支持哪些).{0,30}工具",
            r"(?:你|系统|项目|agentdemo).{0,12}(?:有|支持).{0,30}工具(?:吗|么|？|\?)?",
        )
        return any(re.search(pattern, lowered_message) for pattern in chinese_patterns)

    def _tool_matches_message(self, tool, lowered_message: str) -> bool:
        identifiers = {
            tool.manifest.name.lower(),
            str(tool.provider_tool_id or "").lower(),
            str(tool.server_name or "").lower(),
        }
        if tool.server_name:
            identifiers.add(f"{tool.server_name.lower()} mcp")
            identifiers.add(f"mcp {tool.server_name.lower()}")
        return any(identifier and identifier in lowered_message for identifier in identifiers)
