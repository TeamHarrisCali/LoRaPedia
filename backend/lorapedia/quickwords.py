"""Search words for everyday emergencies, from fixed rules: no model needed.

People ask for help in their own words ("I broke my arm, what do I do?") and an encyclopedia files the answer under *Fracture* and *First aid*.
A small language model can bridge that gap, but safety-tuned ones often refuse exactly the questions that matter most ("I can't provide medical
advice"), so the common situations are handled here, offline and instantly. The words only ever go to the search, never to the model as an order.
Questions that match no rule fall back to asking the model for search words (`Engine._search_words`).
"""
import re

_PART = r"(?:arm|leg|bone|bones|wrist|ankle|finger|fingers|toe|toes|rib|ribs|collarbone|shoulder|hip|foot|hand|jaw|skull|back|neck|nose|knee|elbow)"

# (all of these must match the lower-cased question, the search words). The first rule that matches wins, so the specific ones come first.
RULES: list[tuple[tuple[str, ...], str]] = [
    ((r"\b(?:broke|broken|break|breaks|snapped|cracked|fractur\w*)\b", rf"\b{_PART}\b"), "fracture broken bone first aid splint treatment"),
    ((r"\bfractur\w*\b",), "fracture broken bone first aid splint treatment"),
    ((r"\b(?:chok\w*|can'?t breathe|cannot breathe|something stuck in (?:his|her|my|their) throat)\b",), "choking airway obstruction abdominal thrusts first aid"),
    ((r"\b(?:not breathing|stopped breathing|no pulse|cpr|unconscious|unresponsive|passed out|collapsed)\b",), "cardiopulmonary resuscitation unconscious first aid"),
    ((r"\b(?:heart attack|chest pain)\b",), "myocardial infarction heart attack symptoms first aid"),
    ((r"\bstroke\b", r"\b(?:face|drooping|slurred|speech|arm weak\w*|numb\w*|symptoms?|signs?)\b"), "stroke symptoms first aid"),
    ((r"\b(?:bleed\w*|hemorrhag\w*|haemorrhag\w*|stabbed|gunshot|deep cut)\b",), "bleeding hemorrhage control wound first aid tourniquet"),
    ((r"\b(?:burn|burned|burnt|burns|scald\w*)\b",), "burn injury first aid treatment"),
    ((r"\bsnake", r"\b(?:bit|bite|bites|bitten)\b"), "snakebite envenomation first aid treatment"),
    ((r"\b(?:swallowed|ingested|poison\w*|overdos\w*)\b",), "poisoning ingestion first aid emergency treatment"),
    ((r"\b(?:allerg\w*|anaphyla\w*|bee sting|wasp sting)\b",), "anaphylaxis allergic reaction epinephrine first aid"),
    ((r"\b(?:hypothermi\w*|frostbite|freezing to death|too cold)\b",), "hypothermia frostbite cold first aid treatment"),
    ((r"\b(?:heat ?stroke|heat exhaustion|overheat\w*|dehydrat\w*)\b",), "heat stroke dehydration treatment first aid"),
    ((r"\b(?:drown\w*)\b",), "drowning rescue first aid"),
    ((r"\b(?:seizure\w*|convuls\w*|epilep\w*)\b",), "seizure first aid"),
    ((r"\b(?:concussion|hit (?:my|his|her) head|head injury)\b",), "concussion head injury first aid"),
    ((r"\b(?:sprain\w*|twisted (?:my |his |her )?ankle|pulled (?:a )?muscle)\b",), "sprain strain first aid treatment"),
    ((r"\b(?:infect\w*|pus)\b", r"\b(?:wound|cut|sore|skin|bite|blister)\b"), "wound infection treatment antibiotics first aid"),
    ((r"\b(?:diarrh\w*|vomit\w*)\b",), "diarrhea vomiting dehydration oral rehydration treatment"),
    ((r"\b(?:food poisoning)\b",), "foodborne illness food poisoning treatment"),
    ((r"\b(?:giving birth|in labou?r|childbirth|deliver\w* a baby)\b",), "childbirth labor delivery emergency"),
    ((r"\b(?:toothache|abscess\w*|tooth (?:hurts|pain))\b",), "toothache dental abscess treatment"),
    ((r"\b(?:fever|high temperature)\b",), "fever treatment"),
    ((r"\b(?:purif\w*|disinfect\w*)\b", r"\bwater\b"), "water purification boiling filtration disinfection"),
    ((r"\b(?:safe|clean|drink\w*)\b", r"\bwater\b", r"\b(?:drink|stream|river|pond|lake|well|rain|boil)\w*"), "water purification boiling filtration disinfection"),
    ((r"\b(?:start|make|light|build)\b", r"\bfire\b"), "fire making survival tinder kindling"),
]
_COMPILED = [(tuple(re.compile(p) for p in pats), words) for pats, words in RULES]


def quick_words(question: str) -> str:
    """Search words for a common emergency or survival question, or "" when no rule fits."""
    text = " ".join(question.lower().replace("’", "'").split())
    for pats, words in _COMPILED:
        if all(p.search(text) for p in pats):
            return words
    return ""
