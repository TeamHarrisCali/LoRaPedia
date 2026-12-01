"""Fixed search words for everyday emergencies (no model involved)."""
import pytest

from lorapedia.quickwords import RULES, quick_words

CASES = [
    ("I broke my arm, what do I do?", "fracture"),
    ("my leg is broken", "fracture"),
    ("what do I do about a fractured wrist", "fracture"),
    ("somebody is choking what now", "choking"),
    ("my kid swallowed a battery help", "poisoning"),
    ("I cut my hand badly and it won't stop bleeding", "bleeding"),
    ("how do I treat a burn", "burn"),
    ("he's not breathing", "resuscitation"),
    ("she passed out", "resuscitation"),
    ("I think I'm having a heart attack", "infarction"),
    ("what are the signs of a stroke", "stroke"),
    ("a snake bit my friend", "snakebite"),
    ("she is allergic and her throat is swelling", "anaphylaxis"),
    ("I'm so cold I can't stop shaking, hypothermia?", "hypothermia"),
    ("signs of heat exhaustion", "heat stroke"),
    ("my friend is having a seizure", "seizure"),
    ("I hit my head and feel sick", "concussion"),
    ("she twisted her ankle", "sprain"),
    ("this cut looks infected", "infection"),
    ("kid has diarrhea and won't drink", "diarrhea"),
    ("someone is giving birth, what now", "childbirth"),
    ("bad toothache and no dentist", "toothache"),
    ("how can I make river water safe to drink", "purification"),
    ("how do I purify water", "purification"),
    ("how do I start a fire without matches", "fire"),
    ("I BROKE MY ARM", "fracture"),
    ("what is the treatment for a fracture", "fracture"),
    ("I broke my arm’s cast", "fracture"),
]


@pytest.mark.parametrize("question,word", CASES)
def test_a_common_emergency_gets_encyclopedia_words(question, word):
    assert word in quick_words(question)


@pytest.mark.parametrize("question", [
    "what is the capital of Australia", "who broke the world record for the mile", "what is a quasar", "how does a heat pump work",
    "when did the Berlin Wall fall", "what is stroke order in kanji", "how big is the moon", "who wrote Hamlet", "what is the fire department's number",
    "how tall is Mount Everest", "", "   ",
])
def test_everything_else_is_left_to_the_normal_search(question):
    assert quick_words(question) == ""


def test_a_fracture_beats_a_generic_match():
    assert quick_words("I fell and broke my arm and it is bleeding") .startswith("fracture")  # the first rule that fits wins


def test_every_rule_has_words_to_search_for_and_a_working_pattern():
    import re
    for pats, words in RULES:
        assert words and len(words.split()) <= 12
        for p in pats:
            re.compile(p)
