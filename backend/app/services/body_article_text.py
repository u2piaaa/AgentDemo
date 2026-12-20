"""Find reading passages in a verified namesake article. Never assert a relationship."""

import re

from app.services.body_heraldry import _sentences
from app.services.memory_extract import sensitive

# These cues are for finding passages, including historical and disputed claims.
# A hit is not a proof about the article's subject. Do not promote it to a node.
_TOPICS = {
    "家徽": r"(?:[家族][族庭]?的?)?[徽紋纹]章|[家族][徽旗]|旗[帜幟号號]|徽[记記]|[标標][志誌][是为為]|"
    r"\b(?:sigils?|coats? of arms|heraldry|blazons?|emblems?|banners?)\b",
    "族语": r"族[语語训訓]|家[训訓]|箴言|格言|座右[铭銘]|"
    r"\b(?:(?:house|their|its|family) words|house [a-zÀ-ÿ-]{2,32}['’]s words|"
    r"words of (?:the )?house|motto(?:e?s)?)\b",
    "领地": r"封地|[领領](?:地|土|主|有)|[驻駐]地|居城|家堡|族堡|[统統]治|管[辖轄]|疆域|"
    r"\b(?:seats?|strongholds?|castles?|fiefs?|lands|holdings|domains?|territor(?:y|ies)|ruled?)\b",
    "人物": r"族[长長]|家主|成[员員]|[长長幼次]子|[长長次幼]女|父[亲親]|母[亲親]|"
    r"[继繼]承人|子嗣|婚[约約]|[联聯]姻|嫁[给給入]|[骑騎]士|"
    r"\b(?:heads? of|members?|heirs?|children|sons?|daughters?|brothers?|sisters?|"
    r"marri(?:ed|age)|widows?|knights?|founders?|ancestors?)\b",
    "史事": r"建立|[创創]立|征服|起源|[历歷]史|[战戰](?:役|事|[争爭])|之[战戰]|叛[乱亂]|王朝|起[义義]|"
    r"\b(?:battles?|rebellions?|wars?|found(?:ed|ing)|conque(?:st|red)|insurrections?|uprisings?|"
    r"dynast(?:y|ies)|history|sieges?|invasions?|origins?)\b",
    "文化": r"[习習]俗|婚俗|[风風]俗|文化|信仰|[传傳][统統]|[节節][庆慶]|[礼禮][仪儀]|"
    r"祭[祀典]|成年[礼禮]|宗教|神[庙廟殿]|语言|語言|方言|"
    r"\b(?:customs?|traditions?|festivals?|worship(?:s|ped)?|religion|beliefs?|faith|"
    r"rituals?|cultures?|languages?|dialects?|ceremon(?:y|ies))\b",
    "器物": r"武器|器物|[铠鎧]甲|[宝寶]物|[传傳]家[宝寶]|[剑劍]|匕首|盾牌|[铜銅银銀铁鐵木皮钢鋼]盾|[弯彎]刀|"
    r"[长長]弓|[战戰][斧锤錘]|盔甲|[钢鋼]刀|[长長]矛|"
    r"\b(?:weapons?|relics?|swords?|longswords?|blades?|spears?|axes?|armou?r|"
    r"daggers?|heirlooms?|warhammers?|longbows?|shields?)\b",
}
_KEYWORDS = {name: re.compile(rule, re.IGNORECASE) for name, rule in _TOPICS.items()}
_NOTE = re.compile(r"〔[^〔〕\r\n]{0,240}〕")
_INFLECT = re.compile(
    r"(?:是|[为為]|[绘繪]有|被[称稱]|[领領]有|统治|生[于於]|[建始][于於]|"
    r"\b(?:is|are|was|were|shows?|depicts?|consists?|holds?|ruled|uses?)\b)",
    re.I,
)
_CREST = re.compile(
    r"色|[黑白金红紅蓝藍底银銀绿綠黄黃青]|"
    r"\b(?:field|background|red|gold(?:en)?|blue|green|white|black|silver)\b",
    re.I,
)
_LITERAL = re.compile(r"""[“「『‘"'][^“”「」『』‘’"'\n]{2,95}[”」』’"']""")
_FOCUS = {
    "领地": re.compile(
        r"封地|[领領][地土]|居城|[驻駐]地|[家族]堡|\b(?:seats?|fiefs?|holdings|domains?)\b", re.I
    ),
    "人物": re.compile(
        r"家主|族[长長]|[继繼]承人|族人|[联聯]姻|\b(?:heads? of|heirs?|founders?)\b", re.I
    ),
    "史事": re.compile(
        r"[战戰]役|之[战戰]|叛[乱亂]|起[义義]|\b(?:wars?|battles?|sieges?|rebellions?)\b", re.I
    ),
    "文化": re.compile(
        r"[习習]俗|婚俗|[风風]俗|[传傳][统統]|祭[祀典]|\b(?:rituals?|customs?|traditions?|festivals?)\b",
        re.I,
    ),
    "器物": re.compile(
        r"[传傳]家[宝寶]|祖[传傳]|族[剑劍]|持有|佩[戴带帶劍剑]|出土|\b(?:owns?|wield(?:s|ed)?|heirlooms?|ancestral|possess(?:es|ed)?)\b",
        re.I,
    ),
}
_END = "。；.!！;"


# Ignore a specific non-literal use, not its entire sentence. A sworn
# sword may carry a real blade and an official may own a castle as well.
_NON_LITERAL = {
    "器物": re.compile(
        r"(?:盾牌|[长長]弓|[长長]矛|[剑劍]|[战戰][锤錘斧]|匕首)(?:列[岛島]|群[岛島]|角(?!度)|[岛島堡城镇鎮湾灣港塔谷岬厅廳郡村山兵士])|"
        r"以(?:[饥飢][饿餓]|仇恨|恐[怖惧懼]|沉默|信仰|[谎謊]言|言[语語])(?:作[为為]|[为為])武器|"
        r"\b(?:sworn (?:sword|shield)s?|"
        r"(?:captur(?:e[ds]?|ing)|tak(?:e[ns]?|ing)|conquer(?:s|ed|ing)?|raid(?:s|ed|ing)?) "
        r"the (?-i:Spears|Shields|Swords)|"
        r"(?:\d+|hundred|thousand|score) (?:spears|swords)(?=(?:,| and) (?:[a-z\d-]+ ){0,3}"
        r"(?:infantry|archers|horsemen|cavalry|footmen|knights)\b)|"
        r"(?:sword|shield|longbow|blade|dagger|spear)s? (?:hall|point|town|bay|keep|isles?|islands?|coast|hill|castle)|"
        r"(?:Ser|Sir|Dame|Lady|Lord) (?:[a-z'-]+ ){1,3}of the (?:[a-z-]+ ){0,2}(?:shield|sword)(?=,|$)|"
        r"(?:put|puts|putting)(?: [a-z'-]+){0,5} to the sword|"
        r"(?:lend|lent|lends|pledge|pledged) (?:my|our|their|his|her) swords? to (?:[a-z'-]+ ){0,2}cause|"
        r"(?:gathered|led|leads?|commanded|commands?) (?:[a-z'-]+ ){0,3}(?:spears|swords))\b",
        re.I,
    ),
    "领地": re.compile(
        r"[统統]治[优優][势勢]|\b(?:council|assembly|government|parliamentary|senate|board|committee|advisory) seats?\b|"
        r"\bseats? (?:in|on|at) (?:[a-z-]+ ){0,3}"
        r"(?:council|assembly|board|parliament|senate|committee|table|tribunal)\b",
        re.I,
    ),
    "人物": re.compile(r"族[长長](?=[达達][数數一二三四五六七八九十百千两兩\d])"),
}
_LIST_HEADING = re.compile(
    r"(?:成[员員]|族人|[骑騎]士|\bmembers?\b)[^。.!！；;]{0,32}[:：]\s*$", re.I
)
_IN_PASSING = {
    "史事": re.compile(
        r"^(?:(?:he|she|they|died|killed|slain|lost|injured|after)\b|[他她其]|.{0,9}[中后後]阵亡)",
        re.I,
    ),
    "人物": re.compile(r"(?:常|惯|慣|多|擅[长長]|[习習][惯慣])以[联聯]姻"),
    "领地": re.compile(r"途[经經]|路[过過]|到[达達]|(?:arrive[ds]?|pass(?:ed)? through)\b", re.I),
    "文化": re.compile(
        r"\b(?:arrested|detained|accused|held captive|charged|handed over)\b.*\bthe Faith\b", re.I
    ),
}


def _readings(text: str):
    # Quoted words such as "sword" or "battle" may be a motto. They
    # are not by themselves supporting passages for warfare or weapons.
    motto = _KEYWORDS["族语"].search(text)
    ordinary = text
    if motto:
        ordinary = text[: motto.end()] + _LITERAL.sub(" ", text[motto.end() :])
    for topic, cue in _KEYWORDS.items():
        if topic == "族语":
            if motto:
                yield topic, text
            continue
        if not cue.search(ordinary):
            continue
        candidate = ordinary
        if topic in _NON_LITERAL:
            candidate = _NON_LITERAL[topic].sub(" ", ordinary)
            if candidate != ordinary and not cue.search(candidate):
                continue
        if topic == "人物" and _LIST_HEADING.search(candidate):
            continue
        yield topic, candidate


def find_topics(body: str) -> list[tuple[str, int, int]]:
    """Return at most one literal Unicode range per topic from already masked text."""
    selected: dict[str, tuple[int, int, int]] = {}
    for start, sentence in _sentences(body, reading=True):
        if len(sentence) < 5 or "\0" in sentence or sentence.startswith((">", "#")):
            continue
        # Match outside editorial notes while preserving offsets and the
        # surrounding language of the quote, including any negations.
        text = _NOTE.sub(" ", sentence) if "〔" in sentence else sentence
        matches = list(_readings(text))
        if not matches or sensitive(sentence):
            continue
        end = start + len(sentence)
        if end - start < 480 and end < len(body) and body[end] in _END:
            end += 1
        for key, reading in matches:
            score = int(bool(_INFLECT.search(reading))) + int(10 <= len(reading) <= 240)
            if key == "家徽" and _CREST.search(text):
                score += 3
            if key == "族语" and _LITERAL.search(text):
                score += 3
            if key in _FOCUS and _FOCUS[key].search(reading):
                score += 2
            if key in _IN_PASSING and _IN_PASSING[key].search(reading):
                score -= 2
            if key == "器物" and _KEYWORDS["家徽"].search(reading):
                score -= 1
            if key not in selected or selected[key][0] < score:
                selected[key] = score, start, end
    return [(key, *selected[key][1:]) for key in _TOPICS if key in selected]
