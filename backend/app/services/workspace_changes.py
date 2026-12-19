"""Small per-account invalidation journal shared by the two local listeners.

Only random cursors, random window ids and broad change types are kept here.
PostgreSQL remains authoritative. An expired cursor causes a complete re-read.
"""

from collections import OrderedDict, deque
from dataclasses import dataclass
import re
from uuid import UUID, uuid4

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send


@dataclass(frozen=True)
class Change:
    cursor: str
    view: str | None
    area: str


def view_id(headers: Headers) -> str | None:
    candidate = headers.get("x-agentdemo-view", "")
    return candidate if re.fullmatch("[0-9a-f]{32}", candidate) else None


class WorkspaceChanges:
    def __init__(self, *, owners=256, events=64):
        self.owners = owners
        self.events = events
        self.journals: OrderedDict[UUID, deque[Change]] = OrderedDict()

    def journal(self, owner: UUID):
        if owner not in self.journals:
            if len(self.journals) >= self.owners:
                self.journals.popitem(last=False)
            self.journals[owner] = deque([Change(uuid4().hex, None, "")], maxlen=self.events)
        self.journals.move_to_end(owner)
        return self.journals[owner]

    def mark(self, owner: UUID, view: str | None, area: str):
        self.journal(owner).append(Change(uuid4().hex, view, area))

    def check(self, owner: UUID, view: str | None, after: str | None):
        entries = self.journal(owner)
        areas: set[str] = set()
        if after:
            for event in reversed(entries):
                if event.cursor == after:
                    break
                if not view or view != event.view:
                    areas.add(event.area)
            else:
                areas = {"all"}
        return {
            "cursor": entries[-1].cursor,
            "chats": bool(areas & {"all", "chats"}),
            "library": bool(areas & {"all", "library"}),
        }


def area_for(path: str, method: str = "POST") -> str | None:
    if method == "DELETE" and path.startswith("/api/conversations/"):
        return "all"
    if path.startswith(("/api/conversations", "/api/knowledge")):
        # A new message may also remember an episode in the library.
        return "all" if "/chat/" in path else "chats"
    if path.endswith(("/passages", "/preview")) or path == "/api/workspace/body-index":
        # Building derived document projections changes no user data or library revision.
        return None
    if path.startswith(("/api/workspace/history", "/api/workspace/attachments")):
        return "all"
    if path.startswith(("/api/workspace", "/api/memory")):
        return "library"
    return None


class ChangeMiddleware:
    """Observe completed authenticated mutations, never buffer or rewrite SSE."""

    def __init__(self, app: ASGIApp, changes: WorkspaceChanges):
        self.app = app
        self.changes = changes

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if (scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH", "DELETE"}
                or not (area := area_for(scope["path"], scope["method"]))):
            await self.app(scope, receive, send)
            return
        successful = False

        async def observe(message: Message):
            nonlocal successful
            if message["type"] == "http.response.start":
                successful = 200 <= message["status"] < 300
            elif (successful and message["type"] == "http.response.body"
                  and not message.get("more_body", False)):
                actor = scope.get("state", {}).get("workspace_actor")
                if actor is not None:
                    self.changes.mark(actor, view_id(Headers(scope=scope)), area)
            await send(message)

        await self.app(scope, receive, observe)
