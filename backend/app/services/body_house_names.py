"""Shared boundaries for Chinese house mentions and candidate relation endpoints."""

import re
from collections.abc import Iterator

_NAME = re.compile(r"[\u3400-\u9fff·•・]{1,20}家族")
# Only consume a verb, office or quantity when a separate stem follows it.
# A single numeral in a rare name is not a classifier.
# Attitude, testimony, transfer, conflict and affiliation. Keep modifiers with
# their verb so the preceding personal name does not acquire a trailing 不.
_MODAL = (
    r"(?:不得不|不[敢能禁愿願肯]?|[无無]法|[意企试試][图圖]|公然|想要|深感|"
    r"[转轉]而|向[来來]|需要|[准準][备備]|打算|朗[声聲]|要)"
)
_VERB = (
    r"(?:相信|[坚堅深]信|拜[访訪会會]|[访訪][问問]|否[认認]|提[议議]|[声聲][称稱]|[传傳听聽][闻聞]|"
    r"猜[测測]|[质質]疑|喜[欢歡]|容忍|[爱愛]戴|[欢歡]迎|[担擔]心|[赞讚贊]美|取[悦悅]|"
    r"[转轉]交[给給]|[寻尋]求|倚靠|依[赖賴]|支持|[弥彌][补補]|取得|安[抚撫]|制[约約]|"
    r"投降|迎[战戰]|抵抗|削弱|反叛|[抗反][击擊]|[征共][讨討]|摧[毁毀]|[复復]辟|"
    r"流[经經]|根[据據]|刻[满滿]|指整[个個]|邀[请請]|[觐覲拜约約][见見]|[协協帮幫]助|"
    r"反[对對]|攻打|守[护護]|取代|[联聯][合络絡系繫]|[创創]建|挑[战戰]|威[胁脅]|名[为為]|"
    r"保[护護]|接受|[凭憑]借|使得|不受|[团團][结結]|[纳納]入|服侍|拖欠|出[卖賣][给給]|"
    r"融化|漆成|透露|[获獲]取|[举舉升]起|高[举舉]|[领領拿流缝縫跟][着著]|"
    r"[担擔][忧憂][着著]?|[确確]保|配不上|不像|[变變]得如|可以指|只[称稱]|"
    r"[听聽][说說]|[听聽]到|得知|知道|[预預]言|[证證][实實]|[传傳][达達]|[说說]服|"
    r"暗示[说說]?|警告[说說]?|迫使|[强強]迫|[说說]明|[超胜勝][过過]|"
    r"[讨討][论論]|[调調]停|[夹夾][击擊]|臣服[于於]?|依附[于於]?|[轻輕][视視]|"
    r"恢[复復]|[关關][于於]|填[补補]|[开開]往|通往|[陈陳]列[着著]?|[展显顯]示|"
    r"[归歸][属屬][于於]?|[回迴][归歸]|委[托託]|[转轉]告|[确確][认認]|寄望[于於]?|"
    r"如果|假如|倘若|[虽雖]然|[即纵縱]使|哪怕|[无無][论論])"
)
_OFFICE = r"(?:首[领領]|族[长長]|家主|[公侯伯子]爵|[骑騎]士|[王皇]后|[领領城君]主|[雇僱]主)"
_QUANTITY = (
    r"(?:任何|(?:[上近数數好几幾]?[一两兩二三四五六七八九十百千万萬]{1,6}[几幾余餘多]?|"
    r"[多几幾诸諸]|不少|(?<=[许許]多|[无無][数數])|(?<=[有这這那每某]))[位名個个支户戶])"
)
# A bare classifier is not a name. Check only the suffix adjacent to
# 家族, so numerals in an actual stem (e.g. 七叶) remain intact.
_UNNAMED = re.compile(
    rf"(?:{_QUANTITY}|许多|許多|[无無][数數]|不少|若干|[好几幾多]些|其[他它]|各[个個]|"
    r"[众眾]多|[著知]名|老牌|主要|重要|古老|显赫|顯赫|[强強]大|[贵貴]族|[骑騎]士|"
    r"^(?:某|本|另[一两兩]?|位|[个個]|[几幾]|[诸諸]|所[有属屬]|一[些支户戶]))家族\Z"
)


def unnamed_house(label: str) -> bool:
    return bool(_UNNAMED.search(label))


_WHEN = (
    r"(?:一度|[时時]期|期[间間]|[彼此當当][时時]|此[前后後]|[同翌次][年月日]|初年|"
    r"[时時]候|最[终終]|[与與]此同[时時]|自此以[后後]|"
    r"世[纪紀](?:[上下]半[叶葉]|[初末])?|(?:最[终終]|自己)以|(?:婚|典|葬)[礼禮][中上前后後时時]|"
    r"登[陆陸][\u3400-\u9fff]{2,6}?[前后後时時]|"
    r"(?<=会盟|會盟|之战|之戰|大战|大戰|战争|戰爭|起义|起義|叛乱|叛亂|战役|戰役)"
    r"(?:[结結]束|爆[发發])?[中上前后後时時])"
)
# A single character may be part of a surname. Require its governing word.
_AFTER_WORD = r"(?:(?<=[统統]治)者|(?<=[谈談讲講]到)[说說]|(?<=加入)使|(?<=面[积積])比)"
# The single-character boundaries in _QUANTITY, _WHEN and _AFTER_WORD
# are the only possible splits of a two-character stem.
_SINGLE = frozenset("位名個个支户戶中上前后後时時者说說使比")
_MODAL_END = re.compile(rf"(?<![·•・]){_MODAL}\Z")
_ACTION = re.compile(_VERB)
_PREFIX = re.compile(
    rf"(?<![·•・])(?:{_MODAL}?{_VERB}|{_OFFICE}|{_QUANTITY}|{_WHEN}|{_AFTER_WORD})"
    r"(?=[\u3400-\u9fff][\u3400-\u9fff·•・]{0,19}家族)"
)
_AFTER = re.compile(
    rf"(?<=家族)(?:{_OFFICE}|[联聯][手合]|入住|治下|[领領封]地|[驻駐]地|居城|族徽|[结結]成)?"
)
_OFFICE_AFTER = re.compile(rf"的?{_OFFICE}")
_TENURE = re.compile(
    r"(?<![·•・])(?:[现現时時担擔出兼]任|(?<=曾)任)(?=[\u3400-\u9fff][\u3400-\u9fff·•・]{0,17}家族)"
)
_BRANCH = re.compile(
    r"(?:是|[为為]|乃|[属屬][于於])[\u3400-\u9fff·•・]{1,16}家族的(?:一[个個支])?(?:分支|旁支|支系)"
)
_FULL_FORM = re.compile(r"""(?:全[称稱名]|正式名[称稱])(?:[为為是]|[：:])?[ \t]*[“‘「『《"']?\Z""")


def named_branch(label: str, heading: str, text: str, end: int) -> bool:
    """An ordinary locative is not by itself an assertion of a branch name."""
    start = end - len(label)
    return bool(
        label == heading
        or _BRANCH.match(text, end)
        or _FULL_FORM.search(text, max(0, start - 12), start)
    ) and house_shape(label)


def house_breaks(text: str, basic: re.Pattern[str]) -> Iterator[re.Match[str]]:
    """Refine only the spans that contain 家族. The suffix itself closes a name."""
    cursor = 0
    for cut in basic.finditer(text):
        end = cut.start()
        if text.find("家族", cursor, end) >= 0:
            for mark in _AFTER.finditer(text, cursor, end):
                stop = mark.start()
                if stop <= cursor:
                    continue
                # A long clause can start far outside the largest possible name.
                left = max(cursor, stop - 36)
                if _OFFICE_AFTER.match(text, stop) and (tenure := _TENURE.search(text, left, stop)):
                    yield tenure
                    left = tenure.end()
                if stop - left > 4 or (stop - left == 4 and text[left] in _SINGLE):
                    yield from _PREFIX.finditer(text, left, stop)
                if stop < end:
                    yield mark
                cursor = mark.end()
        # An existing verb boundary may bisect 不敢 + 支持. Split off the
        # modifier before emitting that verb, leaving the previous name whole.
        if (
            end > cursor
            and 2 <= len(cut[0]) <= 4
            and _ACTION.fullmatch(cut[0])
            and (modifier := _MODAL_END.search(text, max(cursor, end - 3), end))
        ):
            yield modifier
        yield cut
        cursor = cut.end()


def house_shape(label: str) -> bool:
    """Validate the whole endpoint. Never replace an action's subject with its object."""
    if not _NAME.fullmatch(label):
        return False
    stem = label[:-2]
    return (
        "家族" not in stem
        and not re.search(r"^[的·•・]|[的·•・]$|[的·•・]{2}", stem)
        and stem.count("的") <= 1
        and not unnamed_house(label)
        and (len(stem) <= 2 or not _PREFIX.search(label))
    )
