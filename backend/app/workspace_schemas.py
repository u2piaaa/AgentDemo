from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=260)]
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1_000_000)]
Color = Literal["iris", "teal", "blue", "amber", "rose", "slate", "green", "coral"]
Icon = Literal[
    "folder",
    "book",
    "briefcase",
    "code",
    "heart",
    "beaker",
    "light",
    "pen",
    "leaf",
    "user",
    "coffee",
    "compass",
]


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    @field_validator("*", mode="before")
    @classmethod
    def reject_nulls(cls, value):
        values = value if isinstance(value, list) else [value]
        if any(isinstance(v, str) and "\0" in v for v in values):
            raise ValueError("文本中含有无效字符")
        return value


class MapPreview(StrictInput):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1600)]


class MemoryScope(StrictInput):
    mode: Literal["universal", "conversation", "spaces", "items", "none"] = "universal"
    space_ids: list[UUID] = Field(default_factory=list, max_length=32)
    item_ids: list[UUID] = Field(default_factory=list, max_length=8)
    edition: Literal["current", "first"] = "current"

    @model_validator(mode="after")
    def validate_scope(self):
        if (self.mode == "spaces") != bool(self.space_ids):
            raise ValueError("请选择有效空间，其他范围请清空空间选择")
        if (self.mode == "items") != bool(self.item_ids):
            raise ValueError("请选择 1 至 8 份资料，其他范围请清空资料选择")
        self.item_ids = sorted(set(self.item_ids))
        if self.mode in {"conversation", "none"} and self.edition != "current":
            raise ValueError("当前范围不读取资料库历史版本")
        self.space_ids = sorted(set(self.space_ids))
        return self


class PassageSelection(StrictInput):
    item_ids: list[UUID] = Field(min_length=1, max_length=8)
    edition: Literal["first", "current"] = "current"
    query: str = Field(default="", max_length=512)


class ContextPassage(StrictInput):
    title: str
    version: int
    passage: int
    content: str
    opening: bool
    matching: Literal["multilingual", "semantic", "hybrid"] | None = None


class ComparisonItem(StrictInput):
    id: UUID
    version: int = Field(strict=True, ge=1, le=2_147_483_647)


class ComparisonSelection(StrictInput):
    items: list[ComparisonItem] = Field(min_length=1, max_length=8)
    space_id: UUID | None = None
    unfiled: bool = Field(default=False, strict=True)


class ComparisonQuery(ComparisonSelection):
    edition: Literal["first", "current"] = "current"
    query: str = Field(default="", max_length=512)


class ComparisonSource(StrictInput):
    slot: int
    title: str
    version: int


class ComparisonPassage(StrictInput):
    role: Literal["primary", "match", "context"]
    passage: int
    start: int
    end: int
    content: str
    opening: bool
    matching: Literal["multilingual", "semantic", "hybrid"] | None = None


class ComparisonResult(ComparisonSource):
    passages: list[ComparisonPassage] = Field(min_length=1, max_length=3)


class SpaceInput(StrictInput):
    name: Name
    description: str = Field(default="", max_length=800)
    keywords: list[Tag] = Field(default_factory=list, max_length=12)
    color: Color = "iris"
    icon: Icon = "folder"


class SpaceView(SpaceInput):
    id: UUID
    revision: int
    updated_at: datetime
    documents: int = 0
    episodes: int = 0
    facts: int = 0


class Trait(StrictInput):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
    enabled: bool = True
    source_message_id: UUID | None = None


class PresetInput(StrictInput):
    kind: Literal["persona", "workflow"]
    name: Name
    instructions: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
    ]
    traits: list[Trait] = Field(default_factory=list, max_length=16)
    color: Color = "teal"
    icon: Icon = "user"


class PresetUpdate(PresetInput):
    expected_updated_at: datetime | None = None


class PresetView(PresetInput):
    id: UUID
    updated_at: datetime


class ItemInput(StrictInput):
    title: Title
    tags: list[Tag] = Field(default_factory=list, max_length=20)
    space_ids: list[UUID] = Field(default_factory=list, max_length=100)


class TextInput(ItemInput):
    content: Body
    kind: Literal["document", "episode"] = "document"
    source_url: str | None = Field(default=None, max_length=2048)
    embed: bool = False


class BookmarkInput(ItemInput):
    message_id: UUID
    first_message_id: UUID | None = None
    answer_index: int | None = Field(None, ge=0, le=2)


class RevisionInput(StrictInput):
    content: Body
    expected_version: int = Field(ge=1)
    embed: bool = False


class BulkAction(StrictInput):
    item_ids: list[UUID] = Field(min_length=1, max_length=100)
    space_id: UUID
    action: Literal["link", "exclude", "reset"]


class BatchItems(StrictInput):
    item_ids: list[UUID] = Field(min_length=1, max_length=100)
    action: Literal["add_tags", "remove_tags", "delete"]
    tags: list[Tag] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def check_tags(self):
        if (self.action == "delete") == bool(self.tags):
            raise ValueError("请选择要操作的标签，删除资料时无需指定标签")
        return self


class ItemView(StrictInput):
    id: UUID
    title: str
    kind: str
    version: int
    tags: list[str]
    updated_at: datetime
    message_id: UUID | None
    first_message_id: UUID | None
    answer_index: int | None
    conversation_id: UUID | None
    document_id: UUID
    preview: str
    source_type: str
    source_uri: str | None
    retrieval_mode: str
    local_index: bool = False
    chunk_count: int
    space_ids: list[UUID]
    automatic_ids: list[UUID]
    excluded_ids: list[UUID]


class LibraryPage(BaseModel):
    items: list[ItemView]
    total: int
    folders: dict[str, int] = Field(default_factory=dict)
    tags: dict[str, int] = Field(default_factory=dict)


class VersionView(BaseModel):
    id: UUID
    title: str
    version: int
    created_at: datetime
    digest: str


class ItemDetail(BaseModel):
    item: ItemView
    content: str
    version: int
    versions: list[VersionView]


class WorkspaceOptions(StrictInput):
    scope: MemoryScope = Field(default_factory=MemoryScope)
    persona_id: UUID | None = None
    include_global: bool = False
    model_ids: list[Name] = Field(default_factory=list, max_length=3)
    auto_route: bool = False
    effort: Literal["low", "medium", "high"] | None = None
    tools_enabled: bool | None = None
    agent_mode: bool = False
    agent_steps: int = Field(default=4, ge=1, le=12)
    summaries_enabled: bool = True
    recall_earlier: bool = False
    graph_recall: bool = True
    semantic: bool = False
    remember: bool = False

    @model_validator(mode="after")
    def compatible(self):
        if self.agent_mode and (
            self.scope.mode == "none" or self.tools_enabled is not True
            or "local" in self.model_ids or len(self.model_ids) > 1 or self.auto_route
        ):
            raise ValueError("分步执行需要选择单个对话模型、允许使用工具和有效的记忆范围")
        if self.scope.mode != "conversation":
            self.recall_earlier = False
        if self.scope.mode == "none" or "local" in self.model_ids:
            self.include_global = False
        if self.remember and (
            self.scope.mode != "spaces"
            or len(self.scope.space_ids) != 1
            or self.scope.edition != "current"
            or "local" in self.model_ids
        ):
            raise ValueError("自动保存问答需要选择单个空间、当前版本和对话模型")
        if self.scope.mode == "none" and (self.persona_id or self.semantic):
            raise ValueError("无记忆模式不能启用画像或资料检索")
        if self.auto_route and (
            len(self.model_ids) != 2 or "local" in self.model_ids or self.effort
        ):
            raise ValueError("自动选择需要两个对话模型，推理强度跟随服务配置")
        if len(set(self.model_ids)) != len(self.model_ids):
            raise ValueError("不能重复选择同一模型")
        if "local" in self.model_ids and (
            len(self.model_ids) > 1 or self.persona_id or self.effort or self.semantic
        ):
            raise ValueError("本地摘录只使用本地文本检索")
        return self


class PreferenceUpdate(StrictInput):
    memory_enabled: bool | None = None
    revision: int = Field(ge=0)
    traits: list[Trait] | None = Field(default=None, max_length=16)
    defaults: WorkspaceOptions | None = None

    @model_validator(mode="after")
    def validate_updates(self):
        if self.memory_enabled is None and self.traits is None and "defaults" not in self.model_fields_set:
            raise ValueError("请指定要修改的设置")
        if self.defaults and (
            self.defaults.remember or self.defaults.semantic or self.defaults.scope.mode == "items"
        ):
            raise ValueError("新对话默认设置不能包含特定资料、语义检索或自动保存")
        return self


class PreferenceView(StrictInput):
    memory_enabled: bool = True
    revision: int = 0
    traits: list[Trait] = Field(default_factory=list)
    defaults: WorkspaceOptions | None = None
