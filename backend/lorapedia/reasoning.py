"""Questions that compare things ("which is smarter: a bird or a fish?"): find the topics, so each can be looked up on its own.

An encyclopedia has an article on birds and an article on fish; it has none that says which is smarter. Searching the whole sentence finds nothing, but searching
"bird intelligence" and "fish intelligence" finds the two passages a person would put side by side. The model is then asked to weigh them and reach a short conclusion
(`Engine._research`). Plain rules recognise the common shapes of such a question, so no model is needed to find the topics.
"""
import re
from dataclasses import dataclass

MAX_TOPICS = 4
MAX_TOPIC_WORDS = 4

# What a comparison word is about, so the search says "intelligence" rather than "smarter" (an article about a topic's intelligence is titled that way).
ABOUT = {
    "smarter": "intelligence", "smartest": "intelligence", "cleverer": "intelligence", "more intelligent": "intelligence", "more clever": "intelligence",
    "bigger": "size", "larger": "size", "biggest": "size", "largest": "size", "smaller": "size", "taller": "height", "tall": "height",
    "faster": "speed", "slower": "speed", "fastest": "speed", "stronger": "strength", "strongest": "strength", "weaker": "strength",
    "heavier": "weight", "lighter": "weight", "older": "age", "younger": "age", "longer": "length", "shorter": "length",
    "hotter": "temperature", "colder": "temperature", "warmer": "temperature", "healthier": "health", "safer": "safety",
    "deadlier": "danger", "more dangerous": "danger", "more poisonous": "toxicity", "more venomous": "venom", "cheaper": "cost", "richer": "wealth",
    "more common": "abundance", "rarer": "rarity", "more popular": "popularity", "more nutritious": "nutrition", "more efficient": "efficiency",
    "better": "", "worse": "", "best": "", "worst": "", "win": "", "more": "",
}
_ARTICLE = re.compile(r"^(?:a|an|the|one|some|any|that|this)\s+", re.I)
_ADJ = r"(?P<attr>(?:more|less|most|least)\s+\w+|\w+er|\w+est|better|worse|best|worst)"

# Each shape names its topics a and b (b may hold "x, y or z"). Matched on the question lower-cased, without its closing punctuation.
_SHAPES = [
    re.compile(rf"^(?:so |ok |okay |hey |tell me )?(?:which|what)(?: one| of (?:these|them|the two))?(?: is| are| has| have| was| were| would be)? {_ADJ}\s*(?:[:,-]|of|between)?\s*(?P<a>.+?)(?:,| or | vs\.? | versus )\s*(?P<b>.+)$"),
    re.compile(rf"^(?:which|what)(?: one)? (?:is|are) {_ADJ},? (?P<a>.+?) or (?P<b>.+)$"),
    re.compile(rf"^(?:is|are|was|were|does|do|can|will) (?:a |an |the )?(?P<a>.+?) {_ADJ} than (?P<b>.+)$"),
    re.compile(rf"^(?:is|are) (?:a |an |the )?(?P<a>.+?) or (?:a |an |the )?(?P<b>.+?) {_ADJ}$"),
    re.compile(r"^who(?: would| will|'d)? (?P<attr>win)(?: a (?:fight|race|battle|contest))?,? (?:between )?(?P<a>.+?) (?:or|vs\.?|versus|and) (?P<b>.+)$"),
    re.compile(r"^(?:compare|comparison of|compare and contrast)\s+(?P<a>.+?)\s+(?:and|to|with|against|vs\.?|versus)\s+(?P<b>.+)$"),
    re.compile(r"^(?:what(?:'s| is| are) the )?(?:differences?|similarit(?:y|ies)|comparison) (?:between|of) (?P<a>.+?) (?:and|vs\.?|versus|with) (?P<b>.+)$"),
    re.compile(r"^(?P<a>[a-z][a-z' -]{1,40}?) (?:vs\.?|versus) (?P<b>[a-z][a-z' -]{1,40})$"),
    re.compile(rf"^(?P<a>[a-z][a-z' -]{{1,40}}?) or (?P<b>[a-z][a-z' -]{{1,40}}?)[:,]? which (?:one )?(?:is )?{_ADJ}$"),
]


@dataclass(frozen=True)
class Plan:
    topics: tuple[str, ...]
    attribute: str  # what is being compared ("intelligence"), or "" when the question names none

    def queries(self) -> list[list[str]]:
        """For each topic, the searches to try in order: the topic with the attribute, then the topic alone."""
        return [[f"{t} {self.attribute}".strip(), t] if self.attribute else [t] for t in self.topics]


def _clean(topic: str) -> str:
    topic = re.sub(r"[?!.:;]+$", "", topic.strip().lower())
    topic = _ARTICLE.sub("", topic).strip(" ,'\"")
    return re.sub(r"\s+", " ", topic)


def _attribute(raw: str | None) -> str:
    if not raw:
        return ""
    raw = raw.strip().lower()
    if raw in ABOUT:
        return ABOUT[raw]
    return raw if raw not in ("better", "worse", "best", "worst", "win") else ""


def split_topics(question: str) -> Plan | None:
    """The things a question compares, or None when it is not a comparison."""
    t = re.sub(r"[\s]+", " ", question.strip().lower().replace("’", "'"))
    t = re.sub(r"[?!.]+$", "", t).strip()
    if not t or len(t) > 200:
        return None
    for shape in _SHAPES:
        m = shape.match(t)
        if not m:
            continue
        parts = [m.group("a")] + re.split(r",\s*(?:or |and )?|\s+(?:or|and|vs\.?|versus)\s+", m.group("b"))
        topics: list[str] = []
        for p in parts:
            c = _clean(p)
            if not c or len(c.split()) > MAX_TOPIC_WORDS:
                return None
            if c not in topics:
                topics.append(c)
        if 2 <= len(topics) <= MAX_TOPICS:
            return Plan(tuple(topics), _attribute(m.groupdict().get("attr")))
    return None
