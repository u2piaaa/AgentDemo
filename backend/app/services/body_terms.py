"""Offline body term candidates. Offsets are Python character indices, never UTF-16.

These are lexical hints, not assertions about identities or relationships. Do not
cache labels or text between calls: independent requests can have different owners.
"""

import re
from dataclasses import dataclass
from heapq import nsmallest

from app.services.body_held_item import holding_stem
from app.services.body_house_names import house_breaks, house_shape, named_branch, unnamed_house


# Blank structural text in-place: deleting a citation would invalidate all later
# offsets, and replacing it by spaces could join two unrelated proper nouns.
_STRUCTURAL = re.compile(
    r"^[ \t]*(?:#{1,6}(?:[ \t]|$)|\[\^?\w+\]:|\[\d+\][ \t]+|"
    r"(?:—|--|©|版权|许可|授权)[^\n]{0,170}(?:贡献者|维基|contributors|CC[ -]BY|Creative Commons)|"
    r"[^\n。]{0,12}(?:资料|对照段?|推测|摘要|导读|提示)。(?:请|仅供|不能|勿|不代表)|"
    r"(?:资料|页面|文档|原文|条目)?(?:来源|链接|网址|编号|标题|路径|标签|分类|站点|署名)[ \t]*[:：·=]|"
    r"(?:条目|网站|文档|文件名|文件|版本|修订|作者|译者|版权|授权|许可|页面|声明|更新时间|元数据|"
    r"(?:另|参|參|详|詳)[见見]|[参參][阅閱]|相关条目|索引|文献|参考资料|脚注|标签组|文档名|来源站点|"
    r"labels?|stage|layer|group|see also|references|external links|"
    r"source|site|title|filename|file|path|tags?|category|categories|url|id|revision|"
    r"author|license|copyright|updated|language|metadata|season|first|last)"
    r"[ \t]*[:：=·]|第[零〇一二三四五六七八九十百千\d]+[章节回卷部](?=[ ·：:]|$)|"
    r"(?:chapter|episode|season|part|volume)[ \t]+(?:\d+|[ivxlcdm]+)\b)[^\n]*"
    r"|〔[^〕\n]{0,300}〕|【[^】\n]{0,160}】|\[[^\]\n]{0,200}\]"
    r"|[(（](?:Chapter|Ch\.|Vol\.|Episode|S\d+E|第|见第|来源)[^）)\n]{0,110}[）)]"
    r"|<[^>\n]{0,180}>|`[^`\n]*`|(?:https?://|www\.)[^\s<>。，！？；]+"
    r"|[#@][\w-]+|(?<![\w.-])[\w.+-]{1,128}(?:@[\w.-]+|"
    r"\.(?:txt|md|docx?|pdf|jsonl?|html?|csv|xml|epub|xlsx?|com|org|net|wiki)\b)"
    r"|\bS\d{1,2}E\d{1,3}\b",
    re.I | re.M,
)
_FENCE = re.compile(r"^[ \t]*(?:`{3}|~{3}).*?(?:\n[ \t]*(?:`{3}|~{3})[^\n]*|\Z)", re.S | re.M)


def _blank(match: re.Match) -> str:
    return "\0" * len(match[0])


# Longer compound endings take precedence over generic place/object markers.
_ZH_SUFFIX = {
    "event": "之战 战役 战争 之乱 叛乱 之变 政变 起义 保卫战 争夺战 围城战 会战 战事 会盟 远征 革命 条约 纪元 时代",
    "house": "家族 世家 宗族 氏族 家系 王室 家门 王朝 一族",
    "culture": "习俗 风俗 传统 庆典 节庆 仪式 节日 信仰 风尚 之礼 祭典 节 祭 语 教",
    "group": "骑士团 军团 兵团 守卫队 佣兵团 使团 卫队 舰队 商队 联盟 行会 公会 教团 修会 学派 教会 部落 军 议会 禁卫 组织",
    "region": "封地 领地 地区 行省 王国 公国 帝国 大陆 群岛 半岛 山脉 平原 草原 荒原 高原 诸岛 诸国 诸邦 间地 省 州 郡",
    "place": "城堡 城镇 庄园 首府 寺院 学院 港口 要塞 宫殿 神庙 灯塔 城池 海峡 山谷 河谷 大道"
    " 城 镇 村 堡 港 湾 岛 关 领 塔 宫 山 河 湖 海 桥 寺 庙 谷 岭 峰 堡垒 林 亭",
    "object": "长剑 战斧 头盔 戒指 权杖 王冠 皇冠 王座 号角 旗帜 盔甲 护符 吊坠 匕首 圣物"
    " 剑 刃 刀 斧 弓 盾 矛 枪 戒 玺 甲 盔 杖 鼎",
}
_ZH_KINDS = {ending: kind for kind, words in _ZH_SUFFIX.items() for ending in words.split()}
_ZH_AREA = set(
    "北方 南方 西方 东方 东境 西境 南境 北境 东部 西部 南部 北部 边境 西陲 北陲 南疆 北疆".split()
)
_HAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
_FULL_NAME = re.compile(r"[\u3400-\u9fff]{1,6}(?:[·•・][\u3400-\u9fff]{1,6}){1,3}")
# Only fold characters used by the patterns, one to one. Both the evidence
# and its offsets refer to the original spelling, including traditional text.
_VARIANTS = (
    "島岛 鎮镇 廟庙 關关 灣湾 橋桥 嶺岭 戰战 劍剑 衛卫 隊队 軍军 節节 語语 國国 區区"
    " 領领 團团 會会 亂乱 護护 慶庆 儀仪 權权 騎骑 學学 長长"
    " 來来 於于 與与 從从 為为 將将 對对 該该 這这 們们 後后 裡里 內内 間间"
    " 聯联 隸隶 屬属 擊击 敗败 進进 駐驻 統统 舉举 傳传 獲获 創创 據据"
    " 寶宝 鋼钢 種种 鐵铁 親亲 錄录 見见 結结 記记 聖圣 參参 術术 峽峡"
    " 紀纪 時时 組组 織织 議议 圍围 襲袭 當当 贈赠 揮挥 斬斩 斷断 鑄铸 盜盗"
    " 發发 動动 許许 選选 終终 壓压 訪访 遷迁 飛飞 駛驶 詳详 閱阅 請请"
).split()
_FOLD = str.maketrans(dict(_VARIANTS))
_HAS_VARIANT = re.compile("[" + "".join(pair[0] for pair in _VARIANTS) + "]")


def same_spelling(left: str, right: str) -> bool:
    """Compare supported character variants without rewriting either source label."""
    return left.translate(_FOLD) == right.translate(_FOLD)


_EN_WORDS = {
    "house": "house family dynasty clan lineage",
    "event": "battle battles siege sieges war wars uprising revolt assault rebellion conquest expedition invasion massacre treaty wedding coronation",
    "region": "north south east west realm region marches lands highlands lowlands empire kingdom "
    "province county territory coast islands isles plains peninsula duchy frontier dominion "
    "kingdoms provinces cities territories realms freehold",
    "place": "castle fort harbor harbour keep citadel city village town hall isle island bay pass "
    "river valley tower hill hills woods port palace lake peak gate bridge forest temple "
    "sea mountains mountain mount fortress stronghold hold abbey shrine tomb haven settlement "
    "landing rock spring springs ridge crossing point cape inlet quay road cliffs grove channel",
    "culture": "festival feast rite rites custom tradition celebration ceremony faith language worship god gods",
    "object": "sword greatsword longsword broadsword blade crown ring staff axe spear shield helm horn relic dagger jewel bow scepter shard throne",
    "group": "order company brotherhood council guard guards guild knights league fleet regiment legion "
    "alliance army watch tribe band battalion companions militia militant militants defenders lords",
}
_EN_KINDS = {word: kind for kind, words in _EN_WORDS.items() for word in words.split()}
_EN_MATERIALS = {"steel", "bronze", "brass"}
_EN_ORDINALS = set("first second third fourth fifth sixth seventh eighth ninth tenth".split())
_EN_CAPITALS = re.compile(r"[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'’A-Z-]+")
_CONNECT = {"of", "the", "de", "del", "la", "van", "von", "di", "du", "da"}
_COMPOUND_PLACE = tuple(
    "harbour harbor castle fort ford town port haven dale hall tower spire mouth falls "
    "bridge brook shire hold watch fell burgh stead".split()
)


def classify_label(label: str) -> str:
    """Best-effort classification from a surface form without a document."""
    label = label.strip()
    if not label:
        return "topic"
    if _HAN.search(label):
        if _HAS_VARIANT.search(label):
            label = label.translate(_FOLD)
        if label in _ZH_AREA:
            return "region"
        for width in (3, 2):
            if len(label) > width and (kind := _ZH_KINDS.get(label[-width:])):
                return kind
        if _FULL_NAME.fullmatch(label):
            return "person"
        if len(label) >= 2:
            return _ZH_KINDS.get(label[-1], "topic")
        return "topic"
    words = label.split()
    first, last = words[0].casefold(), words[-1].casefold()
    if first == "the" and len(words) > 1:
        words = words[1:]
        first = words[0].casefold()
    if first in _EN_ORDINALS and len(words) > 1 and _EN_KINDS.get(words[1].casefold()) == "event":
        return "event"
    if len(words) > 1 and last in _EN_MATERIALS and first not in _EN_KINDS:
        return "object"
    # A geographical head takes precedence in "Dagger Lake", but not in
    # "Siege of Dagger Lake". An explicit family prefix also stays intact.
    if (
        first.endswith("s")
        and _EN_KINDS.get(first) in {"culture", "group"}
        and "of" not in words
        and last not in _EN_KINDS
    ):
        return "topic"
    if first in _EN_KINDS and (
        _EN_KINDS[first] in {"house", "event"} or "of" in words or last not in _EN_KINDS
    ):
        return _EN_KINDS[first]
    if last in _EN_KINDS:
        return _EN_KINDS[last]
    if len(words) >= 2 and last in {"era", "age", "reign", "night"}:
        return "event"
    if first.endswith(("'s", "’s")) and last in {"rest", "end", "reach", "seat", "grave"}:
        return "place"
    if first in {"grey", "gray", "blue", "black", "white", "red", "golden", "green", "royal"}:
        if last.endswith(("ers", "men", "folk")):
            return "group"
    if len(words) == 1 and len(first) >= 7:
        if first.endswith(("lands", "marches", "plains", "isles")):
            return "region"
        if first.endswith(_COMPOUND_PLACE):
            return "place"
    if 2 <= len(words) <= 4 and all(
        _EN_CAPITALS.fullmatch(w) or w in _CONNECT or (i == 1 and w == "I" and len(words) == 3)
        for i, w in enumerate(words)
    ):
        return "person"
    return "topic"


# Use lexical boundaries rather than every substring: a single occurrence of a
# name should not put each of its overlapping bigrams in the cloud.
_ZH_ROLES = set(
    "领主 公爵 侯爵 伯爵 子爵 骑士 亲王 将军 夫人 女王 国王 大王 王子 公主 大臣 爵士 总司令 统帅 总督 指挥官 总指挥官".split()
)
GENERIC_PLACES = frozenset("家族族堡 家族家堡 家族城堡 家堡 族堡 小镇 村镇 城镇 城堡".split())
_ZH_STOP = (
    set(
        "这里 当地 当地人 当时 许多 这次 那里 那个 这个 你们 他们 她们 我们 自己 之后 后来 因此 其中"
        " 一个 一名 一位 有人 曾经 已经 一起 开始 现在 最后 同时 内容 资料 章节 文档 标题 原文 备注"
        " 第一 第二 第三 人物 信息 背景 介绍 梗概 参考 参考资料 外部链接 相关条目 维基 百科 参见"
        " 故事 战斗 士兵 人们 地方 记录 记载 原著 剧集 历史 事件 地点 名称 角色 时间 其他"
        " 武器 佩剑 佩劍 祖传武器 驻地 住所 附近 家乡 所在地 中心 主人 继承人 成员 一员 王位 军队"
        " 之手 之子 之女 之父 之母 父亲 母亲 之妻 之夫 之王 主要人物 贵族 使节 细节 情节"
        " 环节 章节 季节 时节 关节 礼节 小节 末节 音节 贵族家族 家堡 村镇 小镇 小城"
        " 大海 深山 山林 大军 小岛 国都 祖先 索引 贡献信息 编者 维基百科 参考文献"
        " 族语 词语 言语 宗教 主教 进军 冠军 矛盾 孩子 对照 推测 贡献者 居城"
        " 之一 之位 死后 之间 之手后 时候 头衔 身份 可能 本人 所杀 指挥 行军"
        " 手下 麾下 身边 随从 之前 后者 当年 一同 战死 新任 盟友 反对 术语 话语"
        " 大人 之王 私生子 首领 司令 一带 人类 人群 兵器 家教 多种宗教 一习俗 低语 宗教信仰".split()
    )
    | _ZH_ROLES
    | GENERIC_PLACES
    | _ZH_KINDS.keys()
)
_ZH_GENERIC = re.compile(
    r"(?:.{0,8}(?:细节|情节|环节|关节|使节|章节|音节|季节|时节|礼节|之手|主教)|"
    r".{1,5}贵族家族|.{0,8}(?:变节|种习俗)|[项种次](?:传统|习俗|仪式|节日|信仰)|"
    r"(?:主要|重要|当地|古老|强大|其他|庞大|显赫|著名|一个|另一|小|大|贵族|骑士)+"
    r"(?:家族|贵族|氏族|城堡|封地|庄园|领地|部落|城镇|骑士团))"
)
# Match a complete word before its final preposition (e.g. 作+为, 收+到).
# Only expressions beginning with a literal Han character belong here. The
# initial-character check skips hundreds of comparisons at most text positions.
_ZH_WORDS = r"""
作为 称作 收(?:到|留|养) 提到 提及 成了 因为 因此 终于 当选 已经 允许 建议
另见 另有 详见
因(?=[\u3400-\u9fff]{1,10}(?:之战|战争|叛乱|起义|战役)而)
亲自 亲手 陪同 去见 重聚 等人 等不及 眼中 报告 指出 表示 宣布 邀请 吸引 阻止
要求 确定 决定 出现 取得 宣称 觊觎(?!者) 尽管 不过 探访 访问 梦见 处罚 参观 攻击 夺下 攻下 攻克
押送 护送 入主 入侵 并入 逃离 混入
潜进 渗透(?:入|进|到) 进驻 带去 居留 留居 停留 指名 继位 下令 争取
发动 发起 镇压 平定 平息 挑起 突然 卷入 促成 导致 重现 时值 改信 皈依 崇尚
带来 背弃 弃绝 放弃 捍卫 坚持 重返 推测 描绘 记述 讲述 说起
总指挥官 指挥官
出生 出身 位于 坐落 隶属 效忠于 来自 出自 属于 加入 率领 带领 跟随 率军
居住 世居 居于 定居 掌管 保管 保留 占据 统辖 发源 建于 建造 历经 身处 进军
抵达 到达 来到 回到 返回 前往 赶往 逃往 驶向 穿过 经过 渡过 穿越 进入 离开 驻守 驻扎
守卫(?!队) 守护 控制 统治 统领 夺取 占领 攻占 袭击 保卫(?!战) 攻打 击败 攻陷
对抗 背叛 效忠 服务 支持 反对 建立 创建 结盟 联姻 结婚 娶了 嫁给 遇见 会见 会面
偷袭 围攻 进攻 包围 围困 奇袭 突袭 夜袭 退守 救援 拿下 夺回 收复 通过
对付 交付 托付 归顺 归还给? 协助 冒犯 授予 赠予 赐予 转交[给給] 轉交[给給] 交给 嫁入 封君 主家
代表 包括 如同 例如 比如 历史上 一旦 老朋友 朋友 好友 同伴 私生子 陪伴
写给 派出 寻找 负责 同期 回忆 注意 一起 已有 重建 取出 拿出 递上 送给 赠给 给了
砍下 挥起 手举 抄起 斩首 斩断 战胜 抵御 刺杀 行刑 处决 熔化 重铸 打造
保护 登上 坐上 推上 围绕 争夺(?!战) 召开 取代 投靠 侍奉 效力于? 指责 反抗 说服
拜访 会合 见到 带回 签订 守住 命令 杀死 击杀 打败 死于 去世 曾用
担任 成为 继承 获得 发现 拥有 使用 名为 名叫 称为 叫做 又名 庆祝 举行 参加 爆发
献上 带着 携带 手持 持有 佩戴 佩带 佩帶 挥舞 揮舞 铸造 拔出 射落 拿起 守着 留下 传说 记载 用于 认为 以及
之前 之后 期间 当时 这里 他们 我们 他的 她的 后来 随后 常年 主要 古老 祖传
还要 还高 还大 更高 更大 更为 起来比 比起 许多 无数 据说 另外 尊称 参与
拒绝 指挥 任命 同意 提出 告诉 组成 信奉 按照 死后 可能 在场
父亲 母亲 哥哥 弟弟 姐姐 妹妹 儿子 女儿 妻子 丈夫 长子 次子 长女 次女
领主 公爵 侯爵 伯爵 子爵 骑士(?!团) 亲王 将军 夫人 女王 国王 王子 公主 大臣 爵士
总司令 统帅 总督 大人 之王 之手
""".split()
_ZH_INITIALS = "".join(sorted({word[0] for word in _ZH_WORDS}))
_ZH_PHRASE = r"(?=[" + _ZH_INITIALS + r"])(?:" + "|".join(_ZH_WORDS) + r")"
_HOUSE_PROSE = re.compile(r"(?<![·•・])" + _ZH_PHRASE + r"(?=[\u3400-\u9fff])")
_ZH_BREAK = re.compile(
    r"[^·•・\u3400-\u9fff\uf900-\ufaff]+|"
    r"(?:另请)?参[见阅]|"
    r"(?<![·•・])(?:此前|先后)曾?(?:担任|出任|成为)|"
    r"(?:护|押|遣)?送[回往到至]|"
    r"[迁飞派驶]往|"
    r"(?<![第零〇一两二三四五六七八九十百千])[一两二三四五六七八九十]次|"
    r"[一两二三四五六七八九十][座把柄种支位名场个处条间幅件枚艘幢面]|" + _ZH_PHRASE + r"|"
    r"[的了和与及或由从向在于至到为是有将把被对让也并而曾又再其该这那他她它们用]"
)
_ZH_PERSON_CUES = _ZH_ROLES | {"嫁给", "娶了", "会见", "拜访", "遇见"}
# A rank in running prose can be the subject of a verb or modify an office.
# Exclude only whole phrases at this weak name cue. A full name, a place
# suffix or a separate occurrence after a naming cue has its own evidence.
_ZH_ROLE_PROSE = re.compile(
    r"(?:一职|职位|职务|职权|职责|任期|身份|称号|爵位|地位|人选|之[职位名称死])(?:时|后)?|"
    r"(?:单独|共同|相互|彼此|亲自)?(?:会晤|会谈|交谈|谈判|商谈|商议|商讨|讨论|争论|"
    r"交涉|交战|交锋|聚首|发言|出席|赴宴|随行)(?:会议|军务|此事|时|后|前)?|"
    r"(?:辞职|上任|就任|离任|卸任|即位|当权|病重|失踪|身亡|战死|驾崩|成年)(?:时|后|前)?|"
    r"身旁|面前|对面|不久后|先后|早前|前来|应当|可以|说道"
)
_ZH_PLACE_CUES = {"抵达", "到达", "前往", "赶往", "逃往", "驶向", "驻守", "定居", "攻占"}
_ZH_PREFIX = re.compile(
    r"^(?:当|但|着|时期|新任|时任|现任|此时|有些|一些|一群|一只|一滴|一小部分|"
    r"一部分|整个|几个|诸多|所有|战后|北上|南下|以)+"
)
_ZH_DESTINATION = re.compile(r"^(?:回去|去|回|入|位|名|[一二三四五六七八九十百千]+名)")
_ZH_TRAVEL = set(
    "他 她 他们 我们 们 又 也 曾 再 被 亲自 允许 随后 后来 决定 要求 建议 命令 等不及 这 那 该".split()
)
_ZH_JOURNEY = re.compile(r"(.+?[·•・].+?)[去回赴](.+)")
_ZH_EVENT_GLOSS = re.compile(
    r"[（(](?:siege|battle|invasion|assault|capture) of [^）)\n\0]{1,72}[）)]", re.I
)
_ZH_GROUP_CUES = {"加入", "率领", "指挥", "统领", "带领", "隶属", "效忠", "背叛", "效力于", "投靠"}
_ZH_MEMBERS = re.compile(r"的(?:成员|首领|士兵|领袖|军官|指挥官|战士|一员)")
# A generic item or role can still be a recurring topic. It is not a named
# artefact or political faction just because it ends with a type marker.
_COMMON = set(
    "长矛 长枪 宝剑 巨剑 弯刀 短剑 短刀 佩剑 长弓 海军 陆军 守军 叛军 联军 敌军 友军 骑兵 援军 远征军".split()
)
_OBJECT_NOUN = r"(?:兵器|武器|神兵|宝物|神器|佩剑|长剑|大剑|族剑|钢剑|宝剑|利剑|巨剑|战斧|匕首|护符|权杖|传家宝)"
_OBJECT_BEFORE = re.compile(_OBJECT_NOUN + r"(?:名为|名叫|叫做|是)?[‘“「『《']?$")
# Unquoted names require a descriptive weapon noun. A generic noun before
# an occupation or a verb (e.g. 武器师傅 or 匕首刺穿) is too weak.
_ATTACHED_OBJECT = re.compile(
    r"[\u3400-\u9fff]{0,7}?(?:[佩族钢宝巨神]剑|宝刀|家传[兵武]器)"
    r"((?!已经|非常|经常|原本|几乎|完全|击|刺|架|要|送|来|呈|上|下|之|所|给)[\u3400-\u9fff]{2,4})"
)
_OBJECT_ACTIONS = ("砍下", "斩首", "斩断", "抵御", "刺杀", "行刑", "处决")
_OBJECT_CUES = {"用", "使用", "挥起", "手举", "抄起", "拔出", "拿起", "手持"}
_OBJECT_AFTER = re.compile(
    r"[’”」』》']?(?:(?:是|为|乃)(?:一[把柄件])?|，一[把柄件])(?:\w{0,6}的)?" + _OBJECT_NOUN
)
_IDENTITY = re.compile(
    r"(?:[ \t]?[（(][^）)\n\0]{1,72}[）)]，?(?:是|为|乃)|(?:是|为|乃)一[个支种柄把件座])"
    r"[^。；，、\n\0]{0,36}?(剑|刀|弓|护符|武器|器物|钢铁|金属|合金|矿石|军团|组织|"
    r"卫队|议会|舰队|骑士团|半岛|群岛|地区|行省|王国|平原|信仰|仪式|习俗|节日)(?=[。，；、\n]|$)"
)
_NAMED_SWORD = re.compile(r"的[\u3400-\u9fff]{0,9}剑(?=[。，；、\n]|$)")
_ZH_ACTION = re.compile(
    r"(?:(?:举起|挥动|拿起|拔出|使用|手持)?此[把柄件枚]?|[练挥拔磨舞举持])[剑刀枪盾弓斧杖矛]"
)
_ZH_WORK = r"(?:小说|电影|剧集|电视剧|短篇|诗集|漫画)"
_ZH_WORK_BEFORE = re.compile(_ZH_WORK + r"《$")
_ZH_WORK_AFTER = re.compile(r"》(?:是|为)(?:一[部篇本])?" + _ZH_WORK)
_ZH_GENERIC_CULTURE = re.compile(
    r"(?:^|[一几])些(?:习俗|风俗|传统|仪式|节日)$|(?:^|近乎|低声|轻声|附耳|悄声)(?:耳语|低语)$"
    r"|虔[诚誠]信仰$"
)
# Require the whole expression to be generic. Matching a suffix like 一战争
# would also remove a named war ending in 统一战争.
_ZH_UNNAMED = re.compile(
    r"(?:(?:此|另|某|每|多|几)?(?:一|些|个|次|场|项|种|起|波|一系列|一连串)|此|很多|不少|不同|诸多)"
    r"(?:战争|战役|围城战|战事|起义|叛乱|远征|革命|会盟|条约|政变|时代|"
    r"风俗|习俗|仪式|传统|信仰|庆典|节日)"
)
_ZH_CULTURE_ACTION = re.compile(
    r"(?:崇拜(?!者)|虔[诚誠]地?信仰|遵守|遵循|依照|根据|违背|主持|进行|打压)"
    r"(?=[\u3400-\u9fff]{0,12}(?:信仰|风俗|习俗|传统|仪式|教)$)"
)
_ZH_EVENT_INTRO = re.compile(r"(?:发生过?|经历过?|此[次场]|过(?=第[一二三四五六七八九十百]+次))")
_ZH_BATTLE_DESCRIPTION = re.compile(
    r"(?:(?:初|早|前|中|后|晚|末)期|[大小][规規]模|地方性?|首次)"
    r"(?:战役|战事|起义|叛乱)|收尾之战"
)
_ZH_RIVER_SITE = re.compile(
    r"([\u3400-\u9fff]{2,7}[郡州省])?([\u3400-\u9fff]{1,6}河)"
    r"((?:区域|流域)(?:发生|爆发|打[响響])?)?"
)
_ZH_FORD = re.compile(r"的(?:一[个個处處])?渡口")
_ZH_DISTRICT = re.compile("[郡州省]")
_ZH_RELATIVE_RIVER = re.compile(
    r"附近|[以之境]外|[以之][东西東南北]|[东西東南北][面侧边側邊]|^[外旁近经]"
)


def _river_site(label, before, after_region, text, start, heading):
    # An administrative suffix can be part of the river's own name. Require
    # both a location cue and a ford or basin, or an explicit possessive.
    if not after_region and before not in {"在", "于", "位于"}:
        return None
    match = _ZH_RIVER_SITE.fullmatch(label)
    if not match or (not match[3] and not _ZH_FORD.match(text, start + len(label))):
        return None
    area, river = match[1] or "", match[2]
    if _ZH_RELATIVE_RIVER.search(river) or _ZH_DISTRICT.search(river):
        return None
    if after_region:
        return ("", river) if not area else None
    if not area or len(river) < 3 or _ZH_DISTRICT.search(area[:-1]):
        return None
    if same_spelling(area + river, heading):
        return "", area + river
    return area, river


def _generic_object(text: str, start: int, end: int, label: str, before: str) -> bool:
    if before.endswith("《") and (
        _ZH_WORK_BEFORE.search(text[max(0, start - 5) : start]) or _ZH_WORK_AFTER.match(text, end)
    ):
        return True
    if (
        before in {"名叫", "名为", "叫做"}
        or before.endswith(("‘", "“", "「", "『", "《", "'"))
        or _OBJECT_BEFORE.search(text[max(0, start - 10) : start])
    ):
        return False
    return bool(_ZH_ACTION.fullmatch(label)) or (
        before in {"该", "这", "那"} and len(label) == 2 and label[0] in "柄件枚"
    )


def valid_house(label: str) -> bool:
    """A Chinese relation endpoint must already be a complete name."""
    if not house_shape(label):
        return False
    folded = label.translate(_FOLD)
    return not _HOUSE_PROSE.search(folded, 0, len(folded) - 2)


def _chinese(source, add, heading, branches):
    text = source.translate(_FOLD) if _HAS_VARIANT.search(source) else source
    excluded = set()
    cursor, previous = 0, ""
    line = text + "\n"
    place_start, after_place = 0, -1
    for cut in house_breaks(line, _ZH_BREAK) if "家族" in text else _ZH_BREAK.finditer(line):
        start, before = cursor, previous
        cursor, previous = cut.end(), cut[0]
        if not 2 <= cut.start() - start <= 20:
            continue
        # The same duration can follow a possession declaration and a verb.
        source_cue = before
        if before == "是" and text[max(0, start - 4) : start].endswith(("的佩剑是", "的佩劍是")):
            source_cue = "持有"
        label = holding_stem(source_cue, text[start : cut.start()])
        if len(label) < 2 or label in _ZH_STOP or label != label.strip("·•・"):
            continue
        # Match the whole rank before a final 后 can look like a time word.
        # A title by itself, or one embedded in another name, is not enough.
        if label.endswith(("王后", "王妃", "男爵")) and _FULL_NAME.fullmatch(label[:-2]):
            label = label[:-2]
        if label.startswith(("此前", "昔日", "过去", "過去")) and _FULL_NAME.fullmatch(label[2:]):
            start += 2
            label = label[2:]
        # Split only with independent evidence for both halves. A single
        # motion character can be the beginning of the actual place name.
        if (
            (journey := _ZH_JOURNEY.fullmatch(label))
            and _FULL_NAME.fullmatch(journey[1])
            and classify_label(journey[2]) in {"place", "region"}
        ):
            add(start, source[start : start + len(journey[1])], "person")
            start += journey.start(2)
            label = journey[2]
            before = ""
        # Only peel short particles in front of a recognisable name. Treating
        # every 以 or 着 as a word boundary breaks transliterated names.
        if label.startswith("年") and before[-1:].isdigit():
            start += 1
            label = label[1:]
        elif len(label) > 3 and (prefix := _ZH_PREFIX.match(label)):
            rest = label[prefix.end() :]
            if len(rest) >= 3 and classify_label(rest) != "topic":
                start += prefix.end()
                label = rest
        elif (
            len(label) > 3
            and (prefix := _ZH_DESTINATION.match(label))
            and (
                len(prefix[0]) > 1
                or before in _ZH_TRAVEL
                or (before == "登上" and text.startswith(("的船", "的车"), cut.start()))
                or text.startswith(("的路上", "的途中", "参加"), cut.start())
            )
        ):
            rest = label[prefix.end() :]
            if len(rest) >= 3 and classify_label(rest) in {"region", "place"}:
                start += prefix.end()
                label = rest
        # Final 在 can mean "is present" even before punctuation. Require
        # the matching title, or a name cue and no following location.
        if (
            cut[0] == "在"
            and (
                source[start : cut.end()] == heading
                or (
                    (before in _ZH_ROLES or before in {"名叫", "名为", "叫做"})
                    and (cut.end() == len(text) or text[cut.end()] in "，。；！？、：」』”")
                )
            )
            and _FULL_NAME.fullmatch(label + "在")
        ):
            label += "在"
        # Trim a locative or temporal particle only after a recognized name.
        elif (
            len(label) > 2
            and not (label[-3] in "·•・" and label.endswith(("此前", "先后")))
            and (
                label[-1] in "内外中上下里前后时"
                or (label[-1] in "说则等" and _FULL_NAME.fullmatch(label[:-1]))
            )
            and classify_label(label[:-1]) != "topic"
        ):
            label = label[:-1]
        if label in _ZH_STOP or _ZH_GENERIC.fullmatch(label):
            continue
        if "河" in label:
            after_region = (
                start == after_place and classify_label(text[place_start : start - 1]) == "region"
            )
            if site := _river_site(label, before, after_region, text, start, heading):
                area, label = site
                if area:
                    end = start + len(area)
                    add(start, source[start:end], "region")
                    excluded.add(source[start:end])
                    start = end
                elif after_region:
                    excluded.add(source[place_start : start - 1])
                # Recounting raw substrings would move the river's evidence
                # to a preceding namesake battle and count it twice.
                excluded.add(source[start : start + len(label)])
        kind = classify_label(label)
        if kind in {"culture", "event"}:
            if kind == "culture" and (verb := _ZH_CULTURE_ACTION.search(label)):
                # In a name like 祖树崇拜仪式, 崇拜 is a noun, not an instruction
                # to strip everything before the generic noun 仪式.
                rest = label[verb.end() :]
                if not (verb[0] == "崇拜" and verb.start() and rest in _ZH_STOP):
                    start += verb.end()
                    label = rest
            elif kind == "event" and (intro := _ZH_EVENT_INTRO.match(label)):
                start += intro.end()
                label = label[intro.end() :]
            elif before in {"这", "那", "该"} and label[0] in "次场种项":
                # The demonstrative was already consumed by the segmenter.
                start += 1
                label = label[1:]
            if label in _ZH_STOP or _ZH_UNNAMED.fullmatch(label):
                continue
            if (
                kind == "event"
                and _ZH_BATTLE_DESCRIPTION.fullmatch(label)
                and source[start : start + len(label)] != heading
                and before not in {"名为", "称为", "又名", "叫做"}
                and not before.endswith(("“", "「", "『", "‘", '"'))
            ):
                continue
        if kind == "house" and (
            label[:-2] in _ZH_AREA or (label.endswith("家族") and unnamed_house(label))
        ):
            continue
        if kind == "house" and start == after_place:
            full = source[place_start : cut.start()]
            if full in branches or named_branch(full, heading, text, cut.start()):
                start, label = place_start, full
        if (
            before in {"围攻", "攻占", "攻击", "入侵", "攻克"}
            and text[start - len(before) : cut.start()] == heading
            and _ZH_EVENT_GLOSS.match(text, cut.start())
        ):
            # An action can be the title of a specific historical event, but
            # only retain it with a matching definition in the body itself.
            add(start - len(before), source[start - len(before) : cut.start()], "event")
        # In Chinese the object type is often immediately adjacent to its
        # proper name. Keep the name's own span, including in traditional text.
        if (
            len(label) >= 4
            and (attached := _ATTACHED_OBJECT.fullmatch(label))
            and attached[1] not in _ZH_STOP
            and not attached[1].endswith(("给", "着", "战"))
        ):
            start += attached.start(1)
            label = attached[1]
            kind = "object"
        elif label in _COMMON:
            kind = "topic"
        elif (
            before in {"名为", "名叫", "叫做", "是"}
            or before.endswith(("‘", "“", "「", "『", "《", "'"))
        ) and _OBJECT_BEFORE.search(text[max(0, start - 10) : start]):
            kind = "object"
        elif kind == "topic" and len(label) >= 3 and label.endswith("钢"):
            kind = "object"
        elif kind == "topic" and (gloss := _IDENTITY.match(text, cut.start())):
            kind = _ZH_KINDS.get(gloss[1], "object")
        elif kind == "topic" and (
            _OBJECT_AFTER.match(text, cut.start())
            or (before in {"名叫", "名为", "叫做"} and _NAMED_SWORD.match(text, cut.start()))
            or (
                before in _OBJECT_CUES
                and (
                    cut[0] in _OBJECT_ACTIONS
                    or (cut[0] in {"亲自", "亲手"} and text.startswith(_OBJECT_ACTIONS, cut.end()))
                )
            )
        ):
            kind = "object"
        elif (
            kind == "topic"
            and len(label) >= 3
            and label.endswith(("人", "者", "卫"))
            and (
                before in _ZH_GROUP_CUES
                or (before == "了" and text[max(0, start - 3) : start - 1] in _ZH_GROUP_CUES)
                or _ZH_MEMBERS.match(text, cut.start())
            )
        ):
            kind = "group"
        elif kind == "topic" and len(label) <= 4 and before in _ZH_PLACE_CUES:
            kind = "place"
        elif kind == "topic" and len(label) <= 4 and before in _ZH_PERSON_CUES:
            if before in _ZH_ROLES and _ZH_ROLE_PROSE.fullmatch(label):
                excluded.add(source[start : start + len(label)])
                continue
            # A rank also occurs after a name. Do not turn the words following
            # such a suffix into another person (e.g. "...伯爵死后").
            pos = start - len(before)
            if (
                before not in _ZH_ROLES
                or not pos
                or not _HAN.match(text[pos - 1])
                or text[pos - 1] in "名位见的由与和"
            ):
                kind = "person"
        if kind == "culture" and _ZH_GENERIC_CULTURE.search(label):
            continue
        if kind == "object" and _generic_object(text, start, cut.start(), label, before):
            excluded.add(source[start : start + len(label)])
            continue
        if kind != "topic" or len(label) <= 5:
            if kind in {"place", "region"} and cut[0] == "的" and start + len(label) == cut.start():
                place_start, after_place = start, cut.end()
            add(start, source[start : start + len(label)], kind)
    return excluded


_WORD = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9_]+(?:[-’'][A-Za-zÀ-ÖØ-öø-ÿ0-9_]+)*")
_EN_CODE = re.compile("[0-9_]")
_AMBIGUOUS_ROLES = {
    "steward",
    "admiral",
    "chancellor",
    "marshal",
    "lords",
    "ladies",
    "baroness",
    "viscount",
    "viscountess",
    "marquess",
    "marchioness",
}
_JURISDICTION = re.compile(r" (?:of|and) (?:the )?(.+?)(?= and |$)")
_EN_TWO_NAMES = re.compile(r" [A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'’A-Z-]+ (?:I )?[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'’A-Z-]+")
_SURNAME_BEFORE_VERB = re.compile(r" (?:is|was|hails from|served as)\b")
_EN_POSSESSIVE_NOUN = {"end", "rest", "reach", "sons", "son", "daughters", "daughter", "heirs"}
_ROLE = set(
    "lord lady ser sir king queen prince princess duke duchess captain general commander "
    "knight earl master count baron countess".split()
)
_EN_STOP = (
    set(
        "a an the and but or of for from with near between by in at to about over against across into as "
        "on during after before later when until upon while then first last former once finally again "
        "he she they it him her his their its them our there here this that these those we you which "
        "who whom what where how why through though other still also some all only however known "
        "is was were been being have has would could should said tells told found named "
        "afterwards eventually follows following returned brought members several became "
        "made chapter episode section season part volume book recent events character history characters "
        "ruled fought remained called visited travelled traveled reached married lived "
        "appearance references sources source title infobox wiki page article fandom biography "
        "links text document category categories notes appendix overview plot contents introduction "
        "tags name summary synopsis external background culture reference see file origin date birth "
        "death personality region locations families people status father mother spouse children "
        "titles aka religion allegiance language show game series film because years "
        "despite meanwhile another among without instead behind neither either almost already "
        "often since three four saying trying killed kills killing dies died attended served sent appears "
        "second third fourth according himself herself themselves yourself brother daughter short "
        "books seasons episodes novel novels actually never depicted portray portrayed "
        "present throughout makes around remains remembers "
        "although even whereas if unless like unlike outside inside fled succeeds knowing "
        "creating costuming cornering pov".split()
    )
    | _ROLE
)
_DIRECTIONS = {"north", "east", "south", "west"}
_MONTHS = set(
    "january february march april may june july august september october november december".split()
)
_EN_REGION = re.compile(r"\b(?:capital|warden|lord|ruler|seat|king|queen) of the $", re.I)
_CREDIT_BEFORE = re.compile(
    r"\b(?:television series|spin-off|spinoff|prequel|episode of|episodes of|season of|"
    r"podcast:?|television adaptation|premiere of|season \d+ of|"
    r"(?:character|appears|appeared|was cast|role|stunt performer) in|"
    r"(?:writer|director|producer|staff|worked|working) on) [\"“]?$",
    re.I,
)
_CREDIT_AFTER = re.compile(
    r"(?::\s*(?:season|episode|inside the episode)|\.\s+(?:his|her) character description|"
    r",\s+(?:he|she|they)\s+(?:(?:also|first|briefly|initially|will)\s+)?(?:play|portray|appear|voice|perform|"
    r"(?:was|were|is|are)\s+(?:cast|credited|an? stunt)))",
    re.I,
)
_PRODUCTION = re.compile(
    r"\b(?:series|premiere|role|episode|prequel|adaptation|producer|season|podcast|television|"
    r"screenplay|stunt(?:man|woman)?|actor|actress|casting|portray(?:ed|s)?|showrunner)\b",
    re.I,
)
_SENTENCE = re.compile(r"[.!?;\n\r\0]")

# A nearby definition outweighs an ambiguous final noun. Stop at a
# preposition, so a keeper of a weapon is not classified as the weapon.
_EN_DEFINITION = re.compile(
    r"(?:[ \t\0]{1,80}(?:is|was|were|are) |, the )"
    r"(?:(?!(?:for|of|to|on|at|in|with|from|who|and) )[a-z-]{1,22} ){0,6}?"
    r"(greatsword|longsword|broadsword|sword|axe|dagger|spear|blade|shield|"
    r"settlement|lake|city|fortress|castle|island|temple|region|province|"
    r"order|regiment|guild|fleet|brotherhood|military arm|title)"
    r"(?=$|[.,;:!?\r\n\0]| (?:of|in|and|that|which|near|on|to|from|for|with|granted|named|located|owned|used)\b)",
    re.I,
)
_EN_NAMED = re.compile(r"\b(?:sword|blade|dagger|axe|spear|shield) (?:named|called) $", re.I)
_EN_LOCATION = re.compile(
    r"\b(?:near|across|towards?|beyond|beneath|shores? of|banks? of|east of|west of|north of|south of) (?:the )?$",
    re.I,
)
_EN_WORK = re.compile(
    r"\b(?:edition|publication|chapter|adaptation|excerpt|translation) of (?:the )?$", re.I
)
_EN_MEDIA = r"(?:episode|novella|novel|film|short story|screenplay|book)"
# Only walk back through an explicit list of quoted titles. A weapon
# appearing somewhere in a scene description is still a valid artefact.
_EN_TITLE = re.compile(
    r"\b" + _EN_MEDIA + r"s? (?:include |included )?"
    r'(?:["“][^"“”\n\r\0]{1,68}["”](?:, (?:and )?| and )){0,6}'
    r'(?:(?:titled|entitled|called|named) ["“]?|["“])(?:the |an? )?$',
    re.I,
)
_EN_TITLE_DEFINITION = re.compile(
    r'["”]? (?:is|was) (?:the |an? )?(?:(?:\w{1,18}th|first|second|third|final) )?'
    + _EN_MEDIA
    + r"\b",
    re.I,
)


def _production_credit(text, start, end):
    """A work mentioned in a cast credit is not a family, battle or institution."""
    before = _SENTENCE.split(text[max(0, start - 90) : start])[-1]
    if _CREDIT_AFTER.match(text, end) or _CREDIT_BEFORE.search(before):
        return True
    if before.strip() and before.lower().split()[-1] not in {"in", "on", "of", "for", "and"}:
        return False
    after = _SENTENCE.split(text[end : end + 90], maxsplit=1)[0]
    return bool(_PRODUCTION.search(before) or _PRODUCTION.search(after))


def _english(text, add):
    # Bounded lookahead avoids retaining a match object for every word in a book.
    offset = 0
    while token := _WORD.search(text, offset):
        start, offset = token.span()
        value = token[0]
        key = value.casefold()
        ordinal = False
        if key in _EN_ORDINALS and text.startswith(" ", offset):
            following = _WORD.match(text, offset + 1)
            ordinal = bool(
                value.istitle()
                and following
                and following[0].istitle()
                and _EN_KINDS.get(following[0].casefold()) == "event"
            )
        if (key in _EN_STOP and not ordinal) or not 2 <= len(value) <= 36:
            continue
        if key == "consort" and text[max(0, start - 7) : start].endswith(("Queen ", "Prince ")):
            continue
        if (key in _AMBIGUOUS_ROLES or key == "meeting") and _EN_TWO_NAMES.match(text, offset):
            continue
        if not value.isalpha() and _EN_CODE.search(value):
            continue
        if not value.istitle() and not _EN_CAPITALS.fullmatch(value):
            if key in _DIRECTIONS and _EN_REGION.search(text[max(0, start - 28) : start]):
                add(start, value, "region")
            elif key.isalpha() and value.islower() and len(key) >= 5 and key not in _EN_KINDS:
                add(start, value, "topic")
            continue
        cursor = offset
        for _ in range(7):
            if cursor == len(text) or text[cursor] != " ":
                break
            word = _WORD.match(text, cursor + 1)
            if not word or word.end() - start > 72:
                break
            cursor = word.end()
            if word[0] == "and" and text.startswith(" of ", token.end()) and key in _EN_KINDS:
                following = _WORD.match(text, cursor + 1)
                if not following or following[0].casefold() in _EN_KINDS:
                    break
                continue
            if word[0] == "I" and offset == token.end() and cursor == offset + 2:
                # Regnal I, like II or III, must remain between the names.
                # Do not accept isolated initials or a trailing pronoun.
                continue
            if word[0] in _CONNECT:
                # Distinguish "House of <compound name>" from a named family
                # followed by the location of its seat ("House <name> of ...").
                if word[0] == "of" and (
                    (key not in _EN_KINDS and not ordinal)
                    or key in _DIRECTIONS
                    or (_EN_KINDS.get(key) == "house" and offset > token.end())
                ):
                    break
                continue
            if word[0] in _EN_MATERIALS and offset == token.end() and key not in _EN_KINDS:
                offset = cursor
                break
            if word[0].casefold() in _EN_STOP or not _EN_CAPITALS.fullmatch(word[0]):
                # A surname like King can follow a given name in a direct
                # biography. A following title and another name must stay apart.
                if (
                    word[0].istitle()
                    and word[0].casefold() in _ROLE
                    and _SURNAME_BEFORE_VERB.match(text, cursor)
                ):
                    offset = cursor
                break
            offset = cursor
            # A title-case phrase after a person's/family's possessive is
            # often a second name. Keep names such as "Mariner's Landing".
            if word[0].endswith(("'s", "’s")):
                following = _WORD.match(text, offset + 1)
                if following and (
                    _EN_KINDS.get(key) == "house"
                    or (
                        " of " not in text[start:cursor]
                        and following[0].casefold() not in _EN_KINDS
                        and following[0].casefold() not in _EN_POSSESSIVE_NOUN
                    )
                ):
                    break
        label = text[start:offset]
        possessive = label.endswith(("'s", "’s"))
        if possessive:
            label = label[:-2]
        if (
            len(label) < 2
            or label.isupper()
            or label.casefold()
            in {"great houses", "noble houses", "noble families", "lesser houses"}
            or (label.casefold() in _EN_KINDS and label.casefold() not in _DIRECTIONS)
        ):
            continue
        kind = classify_label(label)
        if kind == "object":
            context = text[max(0, start - 24) : start]
            if (
                _EN_TITLE.search(text[max(0, start - 180) : start])
                or _EN_TITLE_DEFINITION.match(text, offset)
                or _EN_WORK.search(context)
                or (
                    context.endswith(("from The ", "in The ", "In The "))
                    and text.startswith((", the ", " ("), offset)
                )
            ):
                continue
            if context.casefold().endswith(("shores of the ", "banks of the ")):
                kind = "place"
        if definition := _EN_DEFINITION.match(text, offset):
            noun = definition[1].casefold()
            kind = {"title": "topic", "military arm": "group"}.get(noun, _EN_KINDS.get(noun))
        if kind == "topic" and text.startswith(" & ", offset):
            continue
        if (
            kind in {"house", "group"}
            and " of " in label
            and _production_credit(text, start, offset)
        ):
            continue
        if key in _AMBIGUOUS_ROLES and kind == "group":
            # A collective title can contain one or more named jurisdictions.
            # Keep both spans, but never infer locations from arbitrary guilds
            # or personal names that lack an independent geographic marker.
            for part in _JURISDICTION.finditer(label):
                area = classify_label(part[1])
                if area in {"place", "region"}:
                    add(start + part.start(1), part[1], area)
        if kind == "topic":
            context = text[max(0, start - 26) : start].lower()
            prefix = context.split()
            if prefix:
                if prefix[-1] in _ROLE:
                    kind = "person"
                elif prefix[-1] in {"named", "called"} and _EN_NAMED.search(context):
                    kind = "object"
                elif (
                    not possessive
                    and label.casefold() not in _MONTHS
                    and (
                        prefix[-1] in {"at", "in", "near", "toward", "across"}
                        or (" " in label and _EN_LOCATION.search(context))
                    )
                ):
                    kind = "place"
        add(start, label, kind)


@dataclass(slots=True)
class _Term:
    label: str
    start: int
    kind: str
    count: int = 1


def extract_terms(title: str, text: str, *, branches: frozenset[str] = frozenset()) -> list[dict]:
    """Rank at most 36 distinct terms; [start:end] quotes the first body hit."""
    if not text:
        return []
    clean = _FENCE.sub(_blank, text) if "```" in text or "~~~" in text else text
    clean = _STRUCTURAL.sub(_blank, clean)
    found: dict[str, _Term] = {}

    def add(start, label, kind):
        key = label.casefold()
        if key in found:
            term = found[key]
            term.count += 1
            if term.kind == "topic":
                term.kind = kind
        else:
            found[key] = _Term(label, start, kind)

    # Metadata such as "[archive · source]" is not a topical title match.
    hint = _STRUCTURAL.sub(" ", title[:260]).casefold().strip()
    chinese = _HAN.search(clean)
    excluded = _chinese(clean, add, hint, branches) if chinese else set()
    if _WORD.search(clean):
        _english(clean, add)

    def rank(term: _Term):
        # Reserve prominence for a full name actually present in the body.
        # Long biographies often use only a first name after the introduction.
        key = term.label.casefold()
        bonus = 12 if key == hint else (2 if key in hint else 0)
        score = (4 if term.kind != "topic" else 0) + bonus + min(term.count, 10)
        return -score, -term.count, term.start, -len(term.label), term.label

    candidates = found.values()
    if chinese:
        given = {
            re.split("[·•・]", t.label, maxsplit=1)[0]
            for t in candidates
            if t.kind == "person" and _FULL_NAME.fullmatch(t.label)
        }
        # A name separated once by grammar can recur inside unsegmented prose.
        # Bound extra scans on long documents to twice the final word budget.
        shortlist = (
            candidates
            if len(found) <= 128 and len(clean) <= 8192
            else nsmallest(72, candidates, key=rank)
        )
        for term in shortlist:
            if term.kind == "house" and term.label.endswith("家族"):
                # Every such suffix is a boundary. Counting raw substrings
                # again would give short names the hits of longer names.
                continue
            if term.label in given:
                # A short given name can end like a place. Do not boost a
                # place hypothesis with every occurrence inside a full name.
                if term.kind == "place":
                    term.kind = "topic"
                continue
            if term.label in excluded or (
                term.kind == "object" and classify_label(term.label) != "object"
            ):
                # Short names can recur in unrelated titles, actions or places.
                # Count the segmented occurrences and retain their evidence.
                continue
            if _HAN.search(term.label):
                term.count = clean.count(term.label)
                term.start = clean.find(term.label)
    ranked = sorted(
        (t for t in candidates if t.kind != "topic" or t.count >= 2 or t.label.casefold() in hint),
        key=rank,
    )
    result = []
    seen = set()
    for term in ranked:
        # The same phrase can have two valid cuts. Prefer one longer mention
        # over its prefix if the two always share the first hit and frequency.
        if (term.start, term.count) in seen:
            continue
        seen.add((term.start, term.count))
        result.append(
            {
                "label": term.label,
                "kind": term.kind,
                "count": term.count,
                "start": term.start,
                "end": term.start + len(term.label),
            }
        )
        if len(result) == 36:
            break
    return result
