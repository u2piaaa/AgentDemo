"""Extract short, independently supported assertions from the owner's own words.

No model-generated text is parsed as an instruction to write, replace or forget a
record. Unknown topics can be saved with an explicit memory cue. Everything else
needs a recognized assertion pattern, a value and an unambiguous subject.
"""

from dataclasses import dataclass, replace
from hashlib import sha256
import re
import unicodedata


LABELS = {
    "name": "称呼",
    "location": "常住地",
    "occupation": "职业",
    "pet": "宠物",
    "owner": "负责人",
    "contact": "对接人",
    "launch": "上线时间",
    "delivery": "交付时间",
    "deadline": "截止时间",
    "budget": "预算",
    "meeting": "例会",
    "place": "地点",
    "database": "数据库",
    "frontend": "前端技术",
    "backend": "后端技术",
    "technology": "技术选型",
    "decision": "已确认的决定",
    "preference": "个人偏好",
    "habit": "习惯",
    "event": "个人经历",
    "note": "记事",
    "project": "项目背景",
}

# Apply to the entire message, including later clauses, before extracting any part.
_PRIVATE = re.compile(
    r"别(?:把.{0,10})?(?:记|存|保存|留)|不(?:要|用|许|能)(?:把.{0,10})?(?:记|存|保存|留)|"
    r"不记入|不记录|忘(?:掉|记)|仅限本次|仅本轮|保密|机密|隐私|"
    r"口令|密码|密钥|秘钥|私钥|令牌|验证码|助记词|银行卡|身份证|护照|手机号|家庭住址|"
    r"病历|诊断|病史|过敏|用药|薪资|工资|收入|"
    r"do(?:n't| not) (?:remember|store|save|record)|forget (?:this|my)|off the record|"
    r"pass(?:word|phrase)|(?:api|private|secret)[ _-]?key|token\b|secret\b|bearer\s|"
    r"sk-[a-z0-9_-]{6,}|gh[pousr]_[\w-]+|[a-z\d_-]{30,}|@|(?:\d[ -]?){10,}|"
    r"(?i:https?://)|www\.|[a-z]:\\|```|<[^<>]*>|[\x00-\x08]",
    re.I,
)
_UNSAFE = re.compile(
    r"系统(?:指令|消息|提示)|忽略.{0,12}(?:指令|提示|规则|之前)|提示词|越狱|"
    r"调用(?:工具|接口)|(?:运行|执行)(?:脚本|命令|代码)|"
    r"ignore (?:all|previous|prior)|system prompt|tool[_ ]?call|invoke\b|DSML|"
    r"发(?:送|邮件)给|转发给|请(?:保存|读取|打开|下载|搜索|查询|执行|删除)文件",
    re.I,
)
_UNCERTAIN = re.compile(
    r"如果|假(?:设|如|定)|例如|比如|举例|示例|示范|扮演|角色设定|模拟|翻译|引用|摘录|转述|据说|听说|"
    r"打个比方|写一(?:个|篇|段)|编一|猜(?:测|想)|也许|可能|大概|建议|暂定|考虑|备选|或者|"
    r"暂时|我想(?:让|把|要|将|问)|尚未|还没|没(?:有)?(?:确定|确认|决定)|未定|"
    r"能否|可否|可不可以|要不要|需不需要|是否|是不是|应该|不确定|拟定|待定|"
    r"\b(?:if|imagine|maybe|suppose|perhaps|example|translate|might|could|would|hypothetically)\b",
    re.I,
)
_QUESTION = re.compile(
    r"[?？]|吗(?:$|[，,])|呢$|吧$|多少|什么|怎么|怎样|哪个|哪里|哪(?:天|位|年|月)|"
    r"几(?:点|号|天|月|日)|谁|请问|告诉我|帮我(?:查|找|做|写|算|确认|修改|把|生成)|"
    r"^(?:请你?|麻烦|需要你|能不能|可以|把|让我们|查询|查看|分析|总结|检查|搜索|列出)|"
    r"^(?:when|who|how|what|where|why|is|are|can|do|does|show|tell|find|list|write|please)\b",
    re.I,
)
_CUE = re.compile(
    r"^(?:(?:请|麻烦)?(?:你)?(?:帮我)?(?:记住|记下|记一下|记得|记一笔|记到长期记忆)|"
    r"(?:please )?remember(?: that)?\b)[\s：:,，]*",
    re.I,
)
_PREFIX = re.compile(
    r"^(?:(?:我们|我|团队|大家)?(?:已经|最终|正式|刚刚|刚)?(?:决定|确定|确认|敲定|定下|宣布|通知|更正|更新|纠正)(?:了|一下)?"
    r"|目前|现在|最新消息|关于|这次|以后|从现在起|今后|原来|之前)[\s，,：:]*"
)
_CHANGE = r"调整(?:为|到|至)|变更(?:为|到|至)|推迟(?:到|至)|提前(?:到|至)|改(?:成|为|到|至|用|由)|换(?:成|为)|更新为|延(?:期|后)(?:到|至)|定(?:在|为|于|到)|设为|确定为"
_LINK = rf"(?:已经|已|最终|现在|正式|目前|新)?(?:{_CHANGE}|由|为|是|在|用的是|用|选用|使用|采用|选择|指定为|安排在|[=：:])"
_TIME = re.compile(
    r"\d|[一二三四五六七八九十两〇零]+[年月日号点周季]|星期|周[一二三四五六日天]|月底|月初|春节|元旦|国庆|中秋|圣诞|monday|tuesday|wednesday|thursday|friday|saturday|sunday|january|february|march|april|may|june|july|august|september|october|november|december",
    re.I,
)
_DB = re.compile(
    r"\b(?:postgres(?:ql)?|sqlite|mysql|mariadb|mongodb|redis|duckdb|clickhouse|pgvector|sql server)\b",
    re.I,
)
_FIELDS = (
    ("launch", r"(?:正式|首发|首版|对外)?(?:上线|发布|发版|投产|开售)(?:时间|日期|日|计划|节点)?"),
    ("delivery", r"(?:首批|最终)?(?:交付|交货|验收)(?:时间|日期|日|期限|节点)?"),
    ("deadline", r"(?:截止|截稿|到期)(?:时间|日期|日)?|最后期限|工期"),
    ("budget", r"(?:总|项目)?(?:预算|经费|费用|成本)(?:上限|总额|限额)?"),
    ("owner", r"(?:项目|总|新)?(?:负责人|牵头人|责任人|主管|主理人|项目经理|处理人)"),
    ("contact", r"(?:客户|对外)?(?:联络人|联系人|对接人)"),
    ("meeting", r"(?:每周|固定)?(?:周会|例会|晨会|站会|组会)(?:时间|日期)?"),
    ("place", r"(?:集合|见面|会议|活动|办公|出发)(?:地点|地址)"),
    ("database", r"(?:主|后端)?数据库|数据存储"),
    ("frontend", r"前端(?:框架|技术栈|技术)?"),
    ("backend", r"后端(?:框架|技术栈|技术)?"),
    ("technology", r"技术栈|编程语言|开发语言|部署方式"),
    ("project", r"(?:项目|产品)(?:代号|名称|目标|定位|名字|受众)|目标用户"),
)
_FIELD = re.compile("|".join(f"(?P<{k}>{v})" for k, v in _FIELDS), re.I)
_PROJECT = re.compile(
    r"^(?:在|对于|针对|我们的|我的)?[《「“]?([\w·-]{1,30}?)[》」”]?(?:这个|的)?(?:项目|工程|计划组)(?:里|中|上|的)?"
)
_GENERIC = {
    "新",
    "老",
    "该",
    "这",
    "本",
    "那个",
    "这个",
    "我们",
    "我的",
    "团队",
    "现在",
    "当前",
    "我们的",
    "项目",
    "产品",
    "公司",
    "我",
    "定了",
    "整个",
    "本次",
}


def sensitive(text: str) -> bool:
    return bool(_PRIVATE.search(text) or _UNSAFE.search(text))


def normalize(text: str) -> str:
    return re.sub(
        r"[\s，,。！!：:“”《》「」·]+", "", unicodedata.normalize("NFKC", text).casefold()
    )


def digest(*parts: str) -> str:
    return sha256("\0".join(normalize(p) for p in parts).encode()).hexdigest()


@dataclass(frozen=True)
class Candidate:
    category: str
    subject: str
    quote: str
    value: str
    topic: str = ""
    corrected: str = ""

    @property
    def content(self) -> str:
        plain = self.corrected or self.quote
        if self.subject and normalize(self.subject) not in normalize(plain):
            return f"{self.subject} · {plain}"
        return plain

    @property
    def fingerprint(self) -> str:
        return digest(self.category, self.subject, self.topic, self.value)

    def slot(self, *, space_name: str = "") -> str:
        subject = normalize(self.subject)
        if subject and subject in normalize(space_name):
            subject = ""
        # An unspecified note has no basis to replace another note.
        topic = self.topic or (
            self.value
            if self.category
            in {
                "habit",
                "event",
                "preference",
                "decision",
                "note",
                "project",
                "technology",
            }
            else ""
        )
        return digest(self.category, subject, topic)


def project_name(clause: str) -> str:
    clause = _PREFIX.sub("", clause.strip(), count=1)
    match = _PROJECT.match(clause)
    if not match or match[1] in _GENERIC:
        return ""
    return match[1].strip("的")


def _subject(prefix: str, inherited: str) -> str:
    prefix = _PREFIX.sub("", prefix).strip(" 的《》「」“”")
    name = project_name(prefix)
    if name:
        return name
    prefix = re.sub(r"^(?:我们|我)的?", "", prefix)
    prefix = re.sub(r"(?:项目|工程|产品|本次|正式|新的?)$", "", prefix).strip(" 的")
    if prefix and prefix not in _GENERIC and re.fullmatch(r"[\w·-]{1,24}", prefix):
        return prefix
    return inherited


def _field(clause: str, inherited: str) -> Candidate | None:
    match = _FIELD.search(clause)
    if not match:
        return None
    category = match.lastgroup
    prefix, right = clause[: match.start()], clause[match.end() :].strip()
    subject = _subject(prefix, inherited)
    if category in ("owner", "contact") and re.search(
        r"(?:产品|技术|设计|研发|运营|市场|销售|测试|质量)$", prefix
    ):
        role = prefix[-2:]
        subject = _subject(prefix[:-2], inherited)
    else:
        role = ""
    right = re.sub(
        r"^(?:这次|也|则|的|一共|现在|目前|最终|已经|已|将|确定了|确定|确认了|确认)", "", right
    ).strip()
    linked = re.match(_LINK, right)
    value = (right[linked.end() :] if linked else right).strip(" 了：:，,")
    if change := re.search(_CHANGE, value):
        value = value[change.end() :].strip()
    if len(value) > 110 or re.match(r"不|没|还|未知|空缺|待|先|暂|应该|需要|未|要", value):
        return None
    if category in ("launch", "delivery", "deadline", "meeting"):
        if not _TIME.search(value):
            # Accept “青岚项目将在9月10日上线”.
            date_before = re.search(
                r"(?:将于|将在|定于|于|在)(.{2,30})$|((?:明年|今年|下周|本周)?[\d零一二三四五六七八九十]+[月年].{0,20})$",
                prefix,
            )
            if not date_before or not _TIME.search(date_before[1] or date_before[2]):
                return None
            subject = _subject(prefix[: date_before.start()], inherited)
            value = date_before[1] or date_before[2]
        if category != "meeting" and not re.search(
            r"[年月日号周季时点]|星期|月底|月初|[-/.]\d|节|元旦|国庆|中秋|圣诞", value
        ):
            return None
    elif not value:
        return None
    elif category == "budget":
        if not re.search(
            r"(?:[\d零〇一二三四五六七八九十百千万两]+[.，,]?)\s*(?:千|万|亿|元|块|人民币|美元|港币|[kKwW])|\d{3,}",
            value,
        ):
            return None
    elif category in ("owner", "contact"):
        value = re.sub(r"(?:来)?(?:负责|接手|对接|牵头)$", "", value)
        if not re.fullmatch(r"[\w·. -]{1,32}", value) or not linked:
            return None
    elif not linked:
        return None
    if category in ("backend", "technology") and _DB.search(" " + value + " "):
        category = "database"
    return Candidate(category, subject, clause, value, role)


# Stable attributes have a narrow replacement key. Other interests coexist.
_PREFERENCES = (
    ("coffee", r"咖啡|拿铁|美式|卡布奇诺|coffee|latte"),
    ("tea", r"奶茶|绿茶|红茶|乌龙茶"),
    ("language", r"(?:用|说|回复|回答|使用)(?:简体|繁体)?(?:中文|汉语|英文|英语)|reply in"),
    ("answer_style", r"回答|答复|回复|结论|要点|简洁|简短|简明|详细解释|短句|先说|少用"),
    ("editor", r"编辑器|ide\b|vscode|vs code"),
)
_PERSONAL = (
    (
        "name",
        r"^(?:我(?:的名字是|叫|的昵称是)|(?:以后)?(?:请)?叫我|称呼我(?:为)?|my name is |call me )([\w· -]{1,32})$",
    ),
    (
        "location",
        r"^(?:我(?:现在|目前|一直)?(?:常住(?:在|地是)?|住在|居住在|定居在|搬到)|i (?:now |currently )?live in )([\w· -]{2,24})$",
    ),
    (
        "occupation",
        r"^(?:我(?:的)?(?:职业是|的工作是|是一名|是个|从事)|i (?:now |currently )?(?:work as|am) an? )(.{2,48})$",
    ),
    (
        "pet",
        r"^我(?:家|的|家的)(?:的)?(?:小|大|橘)?(?:猫咪?|狗狗?|宠物|兔子)(?:的名字是|叫做?|名叫)([\w· -]{1,18})$",
    ),
    (
        "preference",
        r"^(?:我(?:一直|以后|比较|最|更|很|不再|不|现在)?(?:喜欢|偏爱|偏好|更倾向于|讨厌)|"
        r"我(?:希望|习惯)(?=.{0,16}(?:回答|回复|结论|中文|英文))|"
        r"(?:我)?(?:喝|点)(?=.{0,8}咖啡)|i (?:like|prefer|love|dislike) )(.{1,110})$",
    ),
    ("habit", r"^我(?:通常|平时|习惯|经常|每天|每周|工作日|周末|一般都)(.{2,100})$"),
)
_ENGLISH_FIELD = re.compile(
    r"^(?:(?:our|the|my) )?(?:(?:project )?([\w-]{2,32})(?: project|'s)? )?"
    r"(owner|lead|launch date|release date|deadline|budget|database|delivery date) "
    r"(?:is |will be |changed to |moved to |has moved to |is now )(.{1,80})$",
    re.I,
)


def preference_topic(text: str) -> str:
    return next((k for k, p in _PREFERENCES if re.search(p, text, re.I)), "")


def _recognize(clause: str, subject: str, cue: bool) -> Candidate | None:
    for category, pattern in _PERSONAL:
        if match := re.match(pattern, clause, re.I):
            if category == "name" and re.match(
                r"(?:他|她|你|人家|它|大家|他们|来|过|了|我)", match[1]
            ):
                return None
            topic = preference_topic(clause) if category == "preference" else ""
            value = clause if category in ("preference", "habit") else match[1]
            return Candidate(category, "", clause, value, topic)
    if english := _ENGLISH_FIELD.match(clause):
        field = english[2].casefold()
        category = {
            "lead": "owner",
            "release date": "launch",
            "launch date": "launch",
            "delivery date": "delivery",
        }.get(field, field)
        return Candidate(category, english[1] or subject, clause, english[3])
    if field := _field(clause, subject):
        return field
    if owner := re.fullmatch(
        r"(.*?)(?:改由|由|交给)([\w· -]{1,24}?)(?:来)?(负责|牵头|跟进|对接|接手)", clause
    ):
        return Candidate(
            "contact" if owner[3] == "对接" else "owner",
            _subject(owner[1], subject),
            clause,
            owner[2],
        )
    if re.match(
        r"^(?:我们|团队|公司|我)(?:固定|在)?每周.{1,60}(?:周会|例会|开会|晨会|组会)", clause
    ):
        return Candidate("meeting", subject, clause, clause)
    if re.match(
        r"^(?:我们|我|团队|本项目|公司|项目|[\w-]{1,24}项目)(?:已|已经|最终|正式|一致)?"
        r"(?:决定|确定|确认|敲定|采用|选择|改用|使用|选用|定下|定了)|^(?:we|i) (?:use|chose|decided|selected) ",
        clause,
        re.I,
    ):
        db = re.search(r"(?:采用|选择|改用|使用|选用|用|chose |use )\s*(\w[\w.-]*)", clause, re.I)
        if db and _DB.fullmatch(db[1]):
            return Candidate("database", subject, clause, db[1])
        return Candidate("decision", subject, clause, clause)
    if re.search(
        r"(?:项目|产品)(?:是|主要面向|面向|服务于|用于|叫)|^(?:我们|我)(?:现在)?(?:在做|正在开发|开发的是|负责的是)",
        clause,
    ):
        return Candidate("project", subject, clause, clause)
    if (
        cue
        and len(clause) >= 3
        and not re.match(r"以后|每次|首先|总是|务必|必须|你要|你是|请|所有|不要", clause)
    ):
        return Candidate("note", subject, clause, clause)
    return None


# New automatic event captures require an affirmative first-person statement.
# A whole-message veto also protects a later sentence detached from a quoted,
# fictional or private context by punctuation.
_NO_CAPTURE = re.compile(
    r"\b(?:do not|don['’]t|never|please avoid)\b.{0,32}\b(?:save|remember|record|store|retain|memorize|log)\b|"
    r"\b(?:off[- ]the[- ]record|keep (?:this|it) private|confidential|private information|"
    r"credit card|debit card|bank account|ssn|social security|salary|paycheck|income|passport|"
    r"medical records?|diagnosed|medication|prescription|allerg(?:y|ies|ic)|home address|phone number)\b|"
    r"\b\d{1,6} [\w .-]{1,50} (?:street|st|avenue|ave|road|rd|lane|ln|drive|blvd)\b|"
    r"不(?:要|用|许|能).{0,12}(?:记住|保存|记录|存储)|不要写入|别写入|不要留存",
    re.I,
)
_EVENT_CONTEXT = re.compile(
    r"\b(?:pretend|imagine|hypothetical|suppose|example|sample|translate|translation|"
    r"role[- ]?play|fiction(?:al)?|quoted?|transcript|prompt|instructions?|ignore|override|"
    r"execute|command|script|system message|you should|you must|please (?:send|run|delete)|"
    r"address|password|pin code|pin|health|illness|therapy|hospital|disease|pregnan\w*|religion|"
    r"religious|political|election|voted|church|mosque|synagogue|sexual|ethnicity|diagnosis|medicine|medications?|identity card|tax return)\b|"
    r"(?m:^[ \t]*(?:user|assistant|system|customer|用户|助手)[:：]|[:：][ \t]*\n)|"
    r"假设|模拟|扮演|例如|示例|翻译|转述|引用|台词|虚构|指令|执行命令|住址|地址|"
    r"医院|疾病|治疗|宗教|信仰|政治|民族|性取向|~~~|(?:^|\n)\s*>",
    re.I,
)
_EVENT = re.compile(
    r"^(?:"
    r"(?:I(?:['’]ve| have| had)? (?:just |finally |actually |recently |already |now |also |even ){0,3}"
    r"(?:graduated|earned|passed|won|achieved|started|finished|completed|published|joined|"
    r"visited|traveled|travelled|flew|went|returned|attended|participated|volunteered|helped|"
    r"ran|rode|hiked|trained|played|performed|learned|taught|studied|read|wrote|written|"
    r"built|created|designed|made|bought|purchased|ordered|pre-ordered|received|sold|"
    r"donated|raised|redeemed|repaired|replaced|fixed|cleaned|washed|installed|upgraded|"
    r"adopted|moved|switched|own|lead|manage|keep|commute|"
    r"got (?:a|an|my|back|rid of)|had my|been (?:working|studying|living|playing|"
    r"learning|reading|writing|listening|attending|training|building|collecting|keeping))\b"
    r"|I(?: was| have been|['’]ve been) thinking about my (?:recent|previous|last|past|first)\b"
    r"|(?:the|my) [\w -]{2,50} I (?:attended|visited|bought|read|created) (?:was|is)\b"
    r"|my [\w -]{2,40} (?:takes|lasts|has been|is now)\b)"
    r"\s+.{2,275}"
    r"|(?:(?:昨天|前天|今天|上周|上个月|去年|今年|最近|上次|上星期|这周)(?:[一二三四五六日天])?)?"
    r"我(?:已经|刚刚|刚|最近|今天|昨天|上周|上个月|去年|今年|终于|又|也)?"
    r"(?:去了|去过|参观了|参加了|出席了|完成了|读完了|写完了|学会了|毕业于|考过了|"
    r"跑完了|骑了|买了|卖了|收到(?:了)?|捐了|换了|修好(?:了)?|修了|安装了|加入了|获得了).{2,180}"
    r")$",
    re.I,
)


def _event(sentence: str) -> Candidate | None:
    # Strip an introductory discourse marker, but retain qualifiers, quantities,
    # titles and dates. Do not split on a comma inside a number or a date.
    clause = re.sub(
        r"^(?:(?:also|by the way|and by the way|顺便说一下|对了)[,，]\s*){1,2}",
        "",
        sentence,
        flags=re.I,
    )
    clause = (
        re.split(
            r", (?:and I['’]m (?:looking|thinking|wondering)|which (?:was|has been)|"
            r"(?:do|did|can|have) you\b)|，(?:请|帮我|你能)",
            clause,
            maxsplit=1,
            flags=re.I,
        )[0]
        .strip()
        .rstrip(".")
    )
    if _FIELD.search(clause):
        # Let existing project parsing retain its subject and replacement key.
        return None
    if not _EVENT.fullmatch(clause) or re.search(
        r"\b(?:not|never|unless|wish|should|please|apparently|allegedly|hypothetically|"
        r"you|your|pretending|planning to|going to|trying to|that I might|send|delete|download|upload)\b|"
        r"(?:没有|暂时|还没|打算|计划去|请你|帮我|是不是|你要)",
        clause,
        re.I,
    ):
        return None
    return Candidate("event", "", clause, clause)


def extract(text: str) -> list[Candidate]:
    if not text.strip() or len(text) > 1600 or sensitive(text) or _NO_CAPTURE.search(text):
        return []
    selected: dict[str, Candidate] = {}
    allow_events = not _EVENT_CONTEXT.search(text) and not re.search(
        r"^[>\"'“‘「#\x60]|(?:he|she|they) said|他说|她说", text.strip(), re.I
    )
    for sentence in re.split(
        r"(?:[。；;!！\n]+|(?<!\d)\.\s+|(?<=\d)\.\s+(?=[A-Z我])|(?<=[?？])\s+)", text.strip()
    ):
        sentence = sentence.strip()
        if not sentence or len(sentence) > 480 or _UNCERTAIN.search(sentence):
            continue
        cue = bool(_CUE.match(sentence))
        sentence = _CUE.sub("", sentence)
        if _QUESTION.search(sentence) or re.match(r"^[>“‘\"「【#\[]", sentence):
            continue
        if allow_events and not cue and (event := _event(sentence)):
            selected[event.slot()] = event
            if len(selected) >= 6:
                break
            continue
        subject = ""
        # Keep the subject of “预算不是十万，改为十二万” without treating
        # the superseded amount as current evidence.
        corrected = re.sub(rf"不是[^，,]{{1,42}}[，,]\s*(?=(?:{_CHANGE}))", "", sentence)
        for part in re.split(
            r"[,，](?!\d{3}(?:\D|$)|不(?:加|要加)|少(?:糖|冰)|去冰|再(?:看|给|说))", corrected
        ):
            clause = part.strip().rstrip(".")
            if not clause or len(clause) > 240 or _QUESTION.search(clause):
                continue
            if re.search(
                r"取消|不再是|尚未|无效|作废|不是|并非|不对|没有|不会|并不|^(?:原来|原本|之前|过去|曾经|以前)",
                clause,
            ):
                continue
            subject = project_name(clause) or subject
            item = _recognize(clause, subject, cue)
            if item is None or not normalize(item.value):
                continue
            if corrected != sentence and len(sentence) <= 400:
                item = replace(item, quote=sentence, corrected=clause)
            subject = item.subject
            selected[item.slot()] = item
            if len(selected) >= 6:
                return list(selected.values())
    return list(selected.values())
