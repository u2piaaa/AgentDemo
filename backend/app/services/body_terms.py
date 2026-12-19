"""Offline body term candidates. Offsets are Python character indices, never UTF-16.

These are lexical hints, not assertions about identities or relationships. Do not
cache labels or text between calls: independent requests can have different owners.
"""

import re
from dataclasses import dataclass
from heapq import nsmallest


# Blank structural text in-place: deleting a citation would invalidate all later
# offsets, and replacing it by spaces could join two unrelated proper nouns.
_STRUCTURAL = re.compile(
    r"^[ \t]*(?:#{1,6}(?:[ \t]|$)|\[\^?\w+\]:|\[\d+\][ \t]+|"
    r"(?:—|--|©|版权|许可|授权)[^\n]{0,170}(?:贡献者|维基|contributors|CC[ -]BY|Creative Commons)|"
    r"[^\n。]{0,12}(?:资料|对照段?|推测|摘要|导读|提示)。(?:请|仅供|不能|勿|不代表)|"
    r"(?:资料|页面|文档|原文|条目)?(?:来源|链接|网址|编号|标题|路径|标签|分类|站点|署名)[ \t]*[:：·=]|"
    r"(?:条目|网站|文档|文件名|文件|版本|修订|作者|译者|版权|授权|许可|页面|声明|更新时间|元数据|"
    r"另见|参见|相关条目|索引|文献|参考资料|脚注|标签组|文档名|来源站点|"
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
).split()
_FOLD = str.maketrans(dict(_VARIANTS))
_HAS_VARIANT = re.compile("[" + "".join(pair[0] for pair in _VARIANTS) + "]")

_EN_WORDS = {
    "house": "house family dynasty clan lineage",
    "event": "battle siege war uprising revolt assault rebellion conquest expedition invasion massacre treaty wedding coronation",
    "region": "north south east west realm region marches lands highlands lowlands empire kingdom "
    "province county territory coast islands isles plains peninsula duchy frontier dominion "
    "kingdoms provinces cities territories realms freehold",
    "place": "castle fort harbor harbour keep citadel city village town hall isle island bay pass "
    "river valley tower hill hills woods port palace lake peak gate bridge forest temple "
    "sea mountains mountain mount fortress stronghold hold abbey shrine tomb haven settlement "
    "landing rock spring springs ridge crossing point cape inlet quay road cliffs grove channel",
    "culture": "festival feast rite rites custom tradition celebration ceremony faith language worship god gods",
    "object": "sword greatsword longsword broadsword blade crown ring staff axe spear shield helm horn relic dagger jewel bow scepter shard throne",
    "group": "order company brotherhood council guard guild knights league fleet regiment legion "
    "alliance army watch tribe band battalion companions militia militant militants defenders",
}
_EN_KINDS = {word: kind for kind, words in _EN_WORDS.items() for word in words.split()}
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
        first = words[1].casefold()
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
    if 2 <= len(words) <= 4 and all(_EN_CAPITALS.fullmatch(w) or w in _CONNECT for w in words):
        return "person"
    return "topic"


# Use lexical boundaries rather than every substring: a single occurrence of a
# name should not put each of its overlapping bigrams in the cloud.
_ZH_ROLES = set(
    "领主 公爵 侯爵 伯爵 子爵 骑士 亲王 将军 夫人 女王 国王 大王 王子 公主 大臣 爵士 总司令 统帅 总督".split()
)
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
    | _ZH_KINDS.keys()
)
_ZH_GENERIC = re.compile(
    r"(?:.{0,8}(?:细节|情节|环节|关节|使节|章节|音节|季节|时节|礼节|之手|主教)|"
    r".{1,5}贵族家族|.{0,8}(?:变节|种习俗)|"
    r"(?:主要|重要|当地|古老|强大|其他|庞大|显赫|著名|一个|另一|小|大|贵族|骑士)+"
    r"(?:家族|贵族|氏族|城堡|封地|庄园|领地|部落|城镇|骑士团))"
)
_ZH_BREAK = re.compile(
    r"[^·•・\u3400-\u9fff\uf900-\ufaff]+|"
    r"出生|出身|位于|坐落|隶属|效忠于|来自|出自|属于|加入|率领|带领|跟随|率军|"
    r"居住|世居|居于|定居|掌管|保管|保留|占据|统辖|发源|建于|建造|历经|身处|进军|"
    r"抵达|到达|来到|回到|返回|前往|赶往|逃往|驶向|穿过|经过|渡过|穿越|进入|离开|驻守|驻扎|"
    r"守卫(?!队)|守护|控制|统治|统领|夺取|占领|攻占|袭击|保卫(?!战)|攻打|击败|攻陷|"
    r"对抗|背叛|效忠|服务|支持|反对|建立|创建|结盟|联姻|结婚|娶了|嫁给|遇见|会见|会面|"
    r"偷袭|围攻|进攻|包围|围困|奇袭|突袭|夜袭|退守|救援|拿下|夺回|收复|通过|"
    r"对付|交付|托付|归顺|归还给?|协助|冒犯|授予|赠予|赐予|交给|嫁入|封君|主家|"
    r"代表|包括|如同|例如|比如|历史上|一旦|老朋友|朋友|好友|同伴|私生子|陪伴|"
    r"写给|派出|寻找|负责|同期|回忆|注意|一起|已有|重建|取出|拿出|递上|送给|赠给|给了|"
    r"砍下|挥起|手举|抄起|斩首|斩断|战胜|抵御|刺杀|行刑|处决|熔化|重铸|打造|"
    r"保护|登上|坐上|推上|围绕|争夺(?!战)|召开|取代|投靠|侍奉|效力于?|指责|反抗|说服|"
    r"拜访|会合|见到|带回|签订|守住|命令|杀死|击杀|打败|死于|去世|曾用|"
    r"担任|成为|继承|获得|发现|拥有|使用|名为|名叫|称为|叫做|又名|庆祝|举行|参加|爆发|"
    r"献上|带着|携带|手持|佩戴|铸造|拔出|射落|拿起|守着|留下|传说|记载|用于|认为|以及|"
    r"之前|之后|期间|当时|这里|他们|我们|他的|她的|后来|随后|常年|主要|古老|祖传|"
    r"还要|还高|还大|更高|更大|更为|起来比|比起|许多|无数|据说|另外|尊称|参与|"
    r"拒绝|指挥|任命|同意|提出|告诉|组成|信奉|按照|死后|可能|在场|"
    r"父亲|母亲|哥哥|弟弟|姐姐|妹妹|儿子|女儿|妻子|丈夫|长子|次子|长女|次女|"
    r"[一两二三四五六七八九十][座把柄种支位名场个处条间幅件枚艘幢面]|"
    r"领主|公爵|侯爵|伯爵|子爵|骑士(?!团)|亲王|将军|夫人|女王|国王|王子|公主|大臣|爵士|"
    r"总司令|统帅|总督|大人|之王|之手|"
    r"[的了和与及或由从向在于至到为是有将把被对让也并而曾又再其该这那他她它们用]"
)
_ZH_PERSON_CUES = _ZH_ROLES | {"嫁给", "娶了", "会见", "拜访", "遇见"}
_ZH_PLACE_CUES = {"抵达", "到达", "前往", "赶往", "逃往", "驶向", "驻守", "定居", "攻占"}
_ZH_PREFIX = re.compile(
    r"^(?:(?:当|但|以|着|时期|新任|时任|此时|有些|一些|一群|一只|几个|诸多|所有))+"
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
_OBJECT_ACTIONS = {"砍下", "斩首", "斩断", "抵御", "刺杀", "行刑", "处决"}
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


def _chinese(source, add):
    text = source.translate(_FOLD) if _HAS_VARIANT.search(source) else source
    cursor, previous = 0, ""
    for cut in _ZH_BREAK.finditer(text + "\n"):
        start, before = cursor, previous
        cursor, previous = cut.end(), cut[0]
        if not 2 <= cut.start() - start <= 20:
            continue
        label = text[start : cut.start()]
        if label in _ZH_STOP or label != label.strip("·•・"):
            continue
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
        # Trim a locative or temporal particle only after a recognized name.
        if (
            len(label) > 2
            and (
                label[-1] in "内外中上下里前后时"
                or (label.endswith("说") and _FULL_NAME.fullmatch(label[:-1]))
            )
            and classify_label(label[:-1]) != "topic"
        ):
            label = label[:-1]
        if label in _ZH_STOP or _ZH_GENERIC.fullmatch(label):
            continue
        kind = classify_label(label)
        if kind == "house" and label[:-2] in _ZH_AREA:
            continue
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
            or (before in _OBJECT_CUES and cut[0] in _OBJECT_ACTIONS)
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
        if kind != "topic" or len(label) <= 5:
            add(start, source[start : start + len(label)], kind)


_WORD = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9_]+(?:[-’'][A-Za-zÀ-ÖØ-öø-ÿ0-9_]+)*")
_EN_CODE = re.compile("[0-9_]")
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
        "present throughout makes around remains remembers".split()
    )
    | _ROLE
)
_DIRECTIONS = {"north", "east", "south", "west"}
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
    r"(?=$|[.,;:!?\r\n\0]| (?:of|in|and|that|which|near|on|to|from|for|with|granted|named|located|used)\b)",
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
        if key in _EN_STOP or not 2 <= len(value) <= 36:
            continue
        if not value.isalpha() and _EN_CODE.search(value):
            continue
        if not value.istitle() and not _EN_CAPITALS.fullmatch(value):
            if key.isalpha() and value.islower() and len(key) >= 5 and key not in _EN_KINDS:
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
            if word[0] in _CONNECT:
                # Distinguish "House of <compound name>" from a named family
                # followed by the location of its seat ("House <name> of ...").
                if word[0] == "of" and (
                    key not in _EN_KINDS or (_EN_KINDS[key] == "house" and offset > token.end())
                ):
                    break
                continue
            if word[0].casefold() in _EN_STOP or not _EN_CAPITALS.fullmatch(word[0]):
                break
            offset = cursor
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
            if _EN_WORK.search(context) or (
                context.endswith(("from The ", "in The ", "In The "))
                and text.startswith((", the ", " ("), offset)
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
        if kind == "topic":
            context = text[max(0, start - 26) : start].lower()
            prefix = context.split()
            if prefix:
                if prefix[-1] in _ROLE:
                    kind = "person"
                elif prefix[-1] in {"named", "called"} and _EN_NAMED.search(context):
                    kind = "object"
                elif not possessive and (
                    prefix[-1] in {"at", "in", "near", "toward", "across"}
                    or (" " in label and _EN_LOCATION.search(context))
                ):
                    kind = "place"
        add(start, label, kind)


@dataclass(slots=True)
class _Term:
    label: str
    start: int
    kind: str
    count: int = 1


def extract_terms(title: str, text: str) -> list[dict]:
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

    chinese = _HAN.search(clean)
    if chinese:
        _chinese(clean, add)
    if _WORD.search(clean):
        _english(clean, add)

    # Metadata such as "[archive · source]" is not a topical title match.
    hint = _STRUCTURAL.sub(" ", title[:260]).casefold().strip()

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
            if term.label in given:
                # A short given name can end like a place. Do not boost a
                # place hypothesis with every occurrence inside a full name.
                if term.kind == "place":
                    term.kind = "topic"
                continue
            if term.kind == "object" and classify_label(term.label) != "object":
                # Short names are also parts of unrelated places and battles.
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
