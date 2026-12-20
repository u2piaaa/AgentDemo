"""Read a named weapon as the instrument of an action, never as proof of ownership."""

import re

_HAN = r"[\u3400-\u9fff]"
_HONORIFIC = r"(?:爵士|公爵|伯爵|侯爵|夫人|王子|公主)"
ZH_IMPACT = (
    r"(?:[处處][决決死]|[斩斬][首杀殺落断斷]|[杀殺]死|刺[杀殺穿伤傷]|"
    r"[砍割切劈][断斷开開下伤傷]|[击擊][碎杀殺]|射[中杀殺])"
)
_TARGET = r"(?!了)[\u3400-\u9fff·•・]{1,20}"
# Do not swallow an intervening subject as part of a free-form location.
_PLACE = (
    rf"在{_HAN}{{1,11}}[前後后上下内內外里裡旁中边邊畔处處城堡郡村镇鎮港塔桥橋巷场場台臺庭厅廳堂]"
)
_ZH = re.compile(
    rf"(?P<person>{_HAN}{{1,6}}[·•・]{_HAN}{{1,6}}?){_HONORIFIC}?"
    rf"(?:曾)?使?用(?P<house>{_HAN}{{1,10}}家族的)?"
    rf"(?P<type>[族佩巨长長宝寶钢鋼][剑劍]|匕首|[战戰]斧|[宝寶]刀|[长長][矛枪槍弓])"
    rf"(?P<item>{_HAN}{{2,4}}?)(?P<place>{_PLACE})?"
    rf"(?:{ZH_IMPACT}了?{_TARGET}|行刑|(?P<front>[将將把]){_TARGET}{ZH_IMPACT})"
)
# A Chinese name has no whitespace boundary. Do not let a short modifier
# become the tail of a person's name or part of an instrument or location.
_QUALIFIER = re.compile(
    r"^[若据據]|[不没沒未欲想拟擬或谣謠说說称稱假仿]|[试試企][图圖]|打算|[计計][划劃畫]|"
    r"[准準][备備]|命[令人]|[让讓]|要求|希望|[传傳][闻聞言]|否[认認]|如果|可能|可以|"
    r"[决決]定|拒[绝絕]|有意|[将將]要|[复複][制製]|[赠贈]|重[铸鑄]|打造|[转轉]交|"
    r"舞台|[书書画畫梦夢像]中|[梦夢][里裡]|[画畫][像作]|[剧劇]本|故事|[讲講]述|相信|"
    r"的(?:描述|[细細][节節]|[记記][载載]|[报報]道)"
)
_NOT_NAME = re.compile(
    rf"{_HONORIFIC}|[在的和与與给給为為将將把]|[能会會应應可要]$|"
    r"[亲親][自手]|就地|[当當][场場时時]|^曾有|碎片|本人|原料|原型|[样樣]本|替代品"
)

_WORD = r"[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ-]{1,30}"
_TITLE = r"(?:Ser|Sir|Lady|Lord|Captain|King|Queen|Prince|Princess|Commander)"
_PERSON = rf"(?:{_TITLE} )?(?P<person>(?!(?:{_TITLE}|The|House) ){_WORD} {_WORD})"
_WEAPON = (
    r"(?:a|an|the|his|her|their) (?:(?:ancestral|family|steel|silver|iron|bronze) ){0,2}"
    r"(?:sword|longsword|greatsword|dagger|axe|spear|bow)(?: named | called |, | )"
    rf"(?P<item>{_WORD}(?: {_WORD})?)"
)
_OBJECT = rf"(?:(?:a|an|the|his|her|their) (?:[a-z]+ )?[a-z]+|{_WORD}(?: {_WORD})?|him|her|them)"
EN_IMPACT = (
    r"(?:cut|strike|pierce|sever|behead|execute|kill|stab|break|block|slay|defend|fight|wound)"
)
_EN_USES = re.compile(rf"{_PERSON} (?:used|uses) {_WEAPON} to {EN_IMPACT} {_OBJECT}")
_EN_WITH = re.compile(
    rf"{_PERSON} (?:cuts?|struck|strikes|pierce[ds]|severed|severs|beheaded|beheads|"
    rf"execute[ds]|killed|kills|stabbed|stabs|broke|breaks|blocked|blocks) {_OBJECT} with {_WEAPON}"
)


def named_item_use(sentence: str) -> tuple[str, str, str] | None:
    """Require a full personal name, typed weapon and explicit physical action."""
    if "用" in sentence:
        if not (m := _ZH.fullmatch(sentence)) or _QUALIFIER.search(sentence):
            return None
        if _NOT_NAME.search(m["person"]) or _NOT_NAME.search(m["item"]):
            return None
        if m["place"] and re.search(r"[由命请請]|派人", m["place"]):
            return None
        # The ordinary clause parser already handles plain 将/把 after a weapon.
        if m["front"] and not (m["house"] or m["place"] or m["type"].startswith("族")):
            return None
    elif " with " in sentence:
        m = _EN_WITH.fullmatch(sentence)
    elif " use" in sentence:
        m = _EN_USES.fullmatch(sentence)
    else:
        return None
    return (m["person"], "使用过", m["item"]) if m else None
