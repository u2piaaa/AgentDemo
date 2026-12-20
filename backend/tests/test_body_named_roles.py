"""Keep affiliations, kin and weapons grounded in the complete English assertion."""

import pytest

from app.services.body_index import CO_MENTION, analyze


def read(body, title="Harbour Notes"):
    nodes, edges, _ = analyze(title, "📖\n" + body + ".")
    labels = {n["node"]: n["label"] for n in nodes}
    result = []
    for edge in edges:
        if edge["predicate"] == CO_MENTION:
            continue
        excerpt = ("📖\n" + body + ".")[edge["start_char"] : edge["end_char"]]
        left, right = labels[edge["left_node"]], labels[edge["right_node"]]
        assert left in excerpt and right in excerpt
        result.append((left, edge["predicate"], right, excerpt))
    return result


@pytest.mark.parametrize(
    "sentence,actor,role,target",
    [
        (
            "Ser Rowan Hawthorn was a knight of House Hawthorn, the brother of Lynn and Cone Hawthorn",
            "Rowan Hawthorn",
            "曾任家族骑士",
            "House Hawthorn",
        ),
        ("Orla Vain is a knight of House Hawthorn", "Orla Vain", "家族骑士", "House Hawthorn"),
        (
            "Lady Lynn Hawthorn was the younger sister of Lord Rowan Hawthorn and one of his most loyal advisers",
            "Rowan Hawthorn",
            "姐妹",
            "Lynn Hawthorn",
        ),
        (
            "Rowan Hawthorn is the elder brother of Lynn Hawthorn",
            "Lynn Hawthorn",
            "兄弟",
            "Rowan Hawthorn",
        ),
        ("Ser Tor Dusk is the eldest son of Lady Orla Vain", "Orla Vain", "儿子", "Tor Dusk"),
        (
            "Lynn Hawthorn was the only daughter of King Rowan III Hawthorn",
            "Rowan III Hawthorn",
            "女儿",
            "Lynn Hawthorn",
        ),
        (
            "Skyrush is a moon steel blade that was the ancestral weapon of House Hawthorn",
            "House Hawthorn",
            "昔日祖传器物",
            "Skyrush",
        ),
        (
            "Silver Gull is the ancestral sword of House Juniper",
            "House Juniper",
            "祖传器物",
            "Silver Gull",
        ),
        (
            "Snowbeam was the ancestral sword of House Hawthorn",
            "House Hawthorn",
            "昔日祖传器物",
            "Snowbeam",
        ),
        (
            "Sunpetal was a sword owned by Prince Tamar Rowglass",
            "Tamar Rowglass",
            "曾持有",
            "Sunpetal",
        ),
        (
            "Sunpetal is a bronze sword owned by Lord Tamar Rowglass",
            "Tamar Rowglass",
            "持有",
            "Sunpetal",
        ),
        (
            "Starlight is a steel sword that was owned by Lady Tor Dusk",
            "Tor Dusk",
            "曾持有",
            "Starlight",
        ),
    ],
)
def test_explicit_english_relationship_retains_modifiers(sentence, actor, role, target):
    assert read(sentence) == [(actor, role, target, sentence)]


@pytest.mark.parametrize(
    "sentence",
    [
        "Ser Rowan Hawthorn claimed to be a knight of House Hawthorn",
        "Ser Rowan Hawthorn became a knight near House Hawthorn",
        "Ser Rowan Hawthorn was a knight of House Hawthorn or House Juniper",
        "Ser Rowan Hawthorn was a knight of House Hawthorn's guard",
        "Ser Rowan Hawthorn was a knight of House Hawthorn, according to rumor",
        "Ser Rowan Hawthorn was a knight of House Hawthorn, or so he said",
        "Ser Rowan was a knight of House Hawthorn",
        "House Rowglass was a knight of House Hawthorn",
        "Someone says Lynn Hawthorn was the younger sister of Lord Rowan Hawthorn",
        "Lynn Hawthorn was the younger sister of Lord Rowan Hawthorn and Tor Dusk",
        "Lynn Hawthorn was like the younger sister of Lord Rowan Hawthorn",
        "Lynn Hawthorn was the younger sister of Lord Rowan",
        "Lynn Hawthorn was the youngest child of House Hawthorn",
        "Lynn Hawthorn portrayed the daughter of Lord Rowan Hawthorn",
        "Ser Tor Dusk is the only son of Lady Orla Vain in the play",
        "Skyrush is a replica of the ancestral sword of House Hawthorn",
        "Skyrush was a blade that might be the ancestral weapon of House Hawthorn",
        "Skyrush is the ancestral weapon of House Hawthorn and House Juniper",
        "Skyrush is not the ancestral sword of House Hawthorn",
        "Skyrush was described as the ancestral weapon of House Hawthorn",
        "Skyrush is the ancestral sword of House Hawthorn's neighbor",
        "Skyrush is a sword once held by Prince Tamar Rowglass",
        "Skyrush is a weapon depicted as owned by Prince Tamar Rowglass",
        "Skyrush is a sword owned by Prince Tamar Rowglass or Orla Vain",
        "The sword owned by Prince Tamar Rowglass",
        "Skyrush is a sword owned by Tamar",
        "It was a sword owned by Prince Tamar Rowglass",
        "Skyrush is a sword owned by House Juniper",
        "Skyrush is a sword owned by Princess Tamar Rowglass in a dream",
        "Skyrush is a sword owned by Prince Tamar Rowglass, allegedly",
        "Lady Elva Rowglass is the keeper of the ancestral sword of House Hawthorn",
        "Rowglass Keep is home to the ancestral blade of House Hawthorn",
    ],
)
def test_claims_need_a_complete_unambiguous_named_subject(sentence):
    assert not read(sentence)
