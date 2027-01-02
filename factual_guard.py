"""Conservative Tamil/English relation vetoes. No match is never an approval."""
import re
import unicodedata
from dataclasses import dataclass, replace

from speech_verification import tokens


MONTHS = (
    ("January", "ஜனவரி"), ("February", "பிப்ரவரி"), ("March", "மார்ச்"), ("April", "ஏப்ரல்"),
    ("May", "மே"), ("June", "ஜூன்"), ("July", "ஜூலை"), ("August", "ஆகஸ்ட்"),
    ("September", "செப்டம்பர்"), ("October", "அக்டோபர்"), ("November", "நவம்பர்"), ("December", "டிசம்பர்"),
)
OBJECTS = {
    "book": r"\bbooks?\b|புத்தக|நூல்கள்",
    "well": r"\bwells?\b|கிணற",
    "school": r"\bschools?\b|பள்ளி",
    "house": r"\bhouses?\b|வீட",
    "hospital": r"\bhospitals?\b|மருத்துவமனை",
    "student": r"\bstudents?\b|மாணவ",
    "tree": r"\btrees?\b|மரங்கள்|மரங்களை",
    "water": r"\bwater\b|நீர்மட்ட|தண்ணீர்",
    "land": r"\bland\b|நிலத்தை|நிலம்",
    "pond": r"\bponds?\b|குளம்|குளங்",
    "bridge": r"\bbridges?\b|பாலம்|பாலங்",
    "reservoir": r"\breservoirs?\b|நீர்த்தேக்க",
    "camera": r"\bcameras?\b|கேமரா",
    "railway": r"\brailway\b|ரயில் பாதை",
    "road": r"\broads?\b|சாலை",
}
QUALIFIERS = {
    "science": r"\bscience\b|அறிவியல்", "history": r"\bhistory\b|வரலாற்று",
    "math": r"\bmath(?:ematics)?\b|கணித", "medical": r"\bmedical\b|மருத்துவ(?:ப்)? ",
    "government": r"\bgovernment\b|அரசு(?:ப்)? ", "private": r"\bprivate\b|தனியார்",
    "new": r"\bnew\b|புதிய", "only": r"\bonly\b|மட்டும்",
}
UNITS = {
    "km": r"(?<![a-z])(?:km|kilomet(?:res?|ers?))\b|கிலோமீட்டர்|கி\.?மீ",
    "m": r"(?<![a-z])(?:m|met(?:res?|ers?))\b|(?<!கிலோ)மீட்டர்",
    "kg": r"(?<![a-z])(?:kg|kilograms?)\b|கிலோகிராம்|கிலோ(?!மீ)",
    "g": r"(?<![a-z])(?:g|grams?)\b|(?<!கிலோ)கிராம்",
    "litre": r"(?<![a-z])(?:litres?|liters?)\b|லிட்டர்",
    "percent": r"%|\bpercent\b|சதவீத", "rupee": r"₹|\brupees?\b|ரூபாய்",
    "million": r"\bmillion\b|மில்லியன்", "crore": r"\bcrores?\b|கோடி",
}
ACTION = {
    "receive": r"\breceiv(?:e|ed|es)\b|வந்தன|கிடைத்த|பெற்ற",
    "sell": r"\b(?:sold|sell|sells|selling)\b|விற்ற|விற்க|விற்பனை",
    "buy": r"\b(?:bought|buy|buys)\b|வாங்கி|வாங்கு|வாங்கவில்லை",
    "give": r"\b(?:gave|give|donated|donate)\b|கொடுத்த|வழங்கி|நன்கொடை",
    "lend": r"\b(?:lend|lent|loaned)\b|இரவலாக|கடனாக",
    "borrow": r"\bborrow(?:ed|s)?\b|இரவல் வாங்க",
    "return": r"\breturn(?:ed|s)?\b|திருப்பிக் கொடுத்த",
    "own": r"\bown(?:s|ed)?\b|சொந்தம|உரிமைய",
    "open": r"\bopen(?:ed|s)?\b|திறக்க|திறந்த",
    "close": r"\bclos(?:e|ed|es)\b|மூட",
    "fall": r"\b(?:fell|fall|decline|declined|decreased)\b|குறைந்த|சரிந்த|சரிவு",
    "rise": r"\b(?:rose|rise|increased)\b|உயர்ந்த|அதிகரித்த",
}
ENTITIES = {
    "library": r"\blibrary\b|நூலக", "chennai": r"\bchennai\b|சென்னை",
    "madurai": r"\bmadurai\b|மதுரை", "ravi": r"\bravi\b|(?<![ஂ-௿])ரவி",
    "meena": r"\bmeena\b|(?<![ஂ-௿])மீனா", "earth": r"\bearth\b|பூமி",
    "moon": r"\bmoon\b|நிலவ|நிலா|சந்திரன்", "sun": r"\bsun\b|சூரிய",
    "latha": r"\blatha\b|லதா", "arun": r"\barun\b|அருண்|அருணிடம்",
}
UNCERTAIN = re.compile(r"\b(?:unknown|unclear|unconfirmed|possibly|estimated|approximately|might|could)\b|"
                       r"\bmay (?:be|have)\b|no (?:explanation|cause)|not (?:known|established|confirmed)|"
                       r"தெரியவில்லை|தெரியாது|உறுதியில்லை|ருக்கலாம்|சுமார்|பதிவு இல்லை|அறியப்படவில்லை|"
                       r"காரணம் பதிவு செய்யப்படவில்லை")
NEGATIVE = re.compile(r"\b(?:not|never|no|without)\b|இல்லை|வில்லை|கிடையாது|அல்ல(?=\s|$)|நிகழாது")
CAUSE = re.compile(r"\b(?:because|due to|caused by|led to|therefore)\b|காரணமாக|காரணத்தால்|இதனால்|"
                   r"அதனால்|வறட்சியால்|மழையால்|பற்றாக்குறையால்|தான் காரணம்")
CAUSES = {"drought": r"\bdrought\b|வறட்சி", "rain": r"\brain(?:fall)?\b|மழை",
          "funding": r"\bfund(?:ing|s)\b|நிதி"}
NUMBER = re.compile(r"[+-]?\d+(?:\.\d+)?")


def _matches(text, patterns):
    return frozenset(key for key, pattern in patterns.items() if re.search(pattern, text))


def _roles(text):
    roles = set()
    borrowing = re.search(ACTION["borrow"], text)
    # A question about what the viewer sees does not name a recipient of goods.
    text = re.sub(r"(?:^|\s)உங்களுக்கு (?=(?:முதலில் )?என்ன தெரிகிறது)", " ", text)
    # Same-script names outside the bilingual glossary still bind to an
    # explicit grammatical role. Do not guess transliterations.
    for role, pattern in (
        ("owner", r"\b([a-z]+)(?:'s|’s| owns?\b)"),
        ("actor", r"\b([a-z]+) (?:gave|sold|lent|bought|donated)\b"),
        ("to", r"\bto ([a-z]+)\b"),
        ("from", r"\bfrom ([a-z]+)\b"),
        ("owner", r"(?:^|\s)([ஂ-௿]+?)(?:வின்|யின்|வுடைய|யுடைய)(?=\s)"),
        ("to", r"(?:^|\s)([ஂ-௿]+?)(?:வுக்கு|க்கு)(?=\s)"),
    ):
        for token in re.findall(pattern, text):
            if token not in {"the", "a", "an", "was", "were", "it", "his", "her"} and not (
                    _matches(token, ENTITIES) or _matches(token, OBJECTS)):
                roles.add((role, token))
    for name, pattern in ENTITIES.items():
        for match in re.finditer(pattern, text):
            before, after = text[:match.start()], text[match.end():]
            if name in ("earth", "moon", "sun") and (
                    re.match(r"(?:'s|’s|யின்|ின்)?\s+(?:shadow|நிழல்)", after)
                    or re.match(r"\s+casts? (?:its |a )?shadow", after)):
                roles.add(("shadow", name))
            elif re.match(r"(?:வுக்கு|க்கு)(?:ச்)? சொந்த", after):
                roles.add(("owner", name))
            elif re.search(r"\bto $", before) or re.match(r"(?:வுக்கு|க்கு|த்துக்கு|த்திற்கு)", after):
                roles.add(("to", name))
            elif (re.search(r"\bfrom $", before) or re.match(r"(?:விடமிருந்து|யிடமிருந்து|விலிருந்து)", after)
                  or borrowing and (after.startswith(("யிடம்", "விடம்")) or match.group().endswith("ிடம்"))):
                roles.add(("from", name))
            elif re.match(r"(?:'s|’s|வின்|வுடைய|யின்|யுடைய|த்தின்)", after):
                roles.add(("owner", name))
            elif re.match(r"\s+(?:owns?|owned)\b", after):
                roles.add(("owner", name))
            elif re.search(r"\bowned by $", before):
                roles.add(("owner", name))
            elif re.match(r"\s+received\b", after):
                roles.add(("to", name))
            elif name in ("ravi", "meena", "latha", "arun") and not re.search(r"\bby $", before):
                roles.add(("actor", name))
    return frozenset(roles)


@dataclass(frozen=True)
class Fact:
    dates: frozenset
    amounts: tuple
    objects: frozenset
    units: frozenset
    qualifiers: frozenset
    entities: frozenset
    roles: frozenset
    actions: frozenset
    negative: bool
    uncertain: bool
    causal: bool
    causes: frozenset

    def supports(self, claim):
        if not (claim.dates <= self.dates and claim.objects <= self.objects
                and claim.entities <= self.entities and claim.roles <= self.roles
                and claim.actions <= self.actions and claim.qualifiers <= self.qualifiers):
            return False
        if claim.amounts and (claim.amounts != self.amounts or claim.units != self.units
                              or (self.objects and not claim.objects and not claim.units)):
            return False
        if claim.units and claim.units != self.units:
            return False
        if claim.causal and (not self.causal or not claim.causes or claim.causes != self.causes):
            return False
        if claim.uncertain != self.uncertain or claim.negative != self.negative:
            return False
        return True

    def contradicts(self, claim):
        # Only compare like-for-like records: a different date or owner may
        # legitimately have another value for the same kind of measurement.
        if not (claim.dates or claim.roles or claim.entities) or not claim.objects:
            return False
        if (self.dates, self.objects, self.entities, self.roles, self.actions, self.qualifiers) != (
                claim.dates, claim.objects, claim.entities, claim.roles, claim.actions, claim.qualifiers):
            return False
        return (self.negative != claim.negative or self.uncertain != claim.uncertain
                or bool(self.amounts and claim.amounts and self.amounts != claim.amounts))


def _fact(text):
    values = NUMBER.findall(" ".join(tokens(re.sub(r"(?<=\d),(?=\d{3}\b)", "", text))))
    years = {n for n in values if re.fullmatch(r"(?:18|19|20)\d{2}", n)}
    months = {en for en, ta in MONTHS if re.search(
        rf"\b{en.lower()}\b(?! (?:be|have)\b)|(?:^|\s){ta}(?:யில்|இல்|ல்)?(?=\s|$)", text)}
    uncertain = bool(UNCERTAIN.search(text))
    # In these compounds the verbs mean borrow/return, not purchase/donate.
    verbs = text.replace("இரவல் வாங்கி", "borrowed ").replace("திருப்பிக் கொடுத்த", "returned ")
    actions = _matches(verbs, ACTION)
    if {"borrow", "return"} <= actions:
        actions = (actions - {"borrow", "return"}) | {"returned_loan"}
    if "lend" in actions:
        actions = actions - {"give"}
    return Fact(frozenset(years | months), tuple(v for v in values if v not in years),
                _matches(text, OBJECTS), _matches(text, UNITS), _matches(text, QUALIFIERS),
                _matches(text, ENTITIES), _roles(text), actions,
                bool(NEGATIVE.search(UNCERTAIN.sub("", text))), uncertain,
                bool(CAUSE.search(text)), _matches(text, CAUSES))


def _clauses(text):
    # Split only at an identifiable second assertion. Keep decimal points intact.
    if re.search(ACTION["borrow"], text):
        text = re.sub(r"\band returned it\b", "returned it", text)
    text = re.sub(r"((?:19|20)\d{2}(?:ல்|இல்)\s.+?)\s+(?=(?:19|20)\d{2}(?:ல்|இல்)\s)", r"\1;", text)
    text = re.sub(r"(?<=களும்)\s+(?=(?:" + "|".join(ta for _, ta in MONTHS) + r")\s)", ";", text)
    return [c.strip() for c in re.split(r";|\s+(?:and|மற்றும்)\s+", text) if c.strip()]


def _facts(text):
    text = unicodedata.normalize("NFC", text).casefold().replace("கி.மீ", "கிமீ")
    for sentence in re.split(r"[;!?\n]|(?<!\d)\.|\.(?!\d)", text):
        previous = None
        for clause in _clauses(sentence):
            fact = _fact(clause)
            # "80 books in May and 50 in June": only inherit within that sentence.
            if (previous and previous.amounts and previous.objects and not previous.units
                    and fact.amounts and not fact.objects and not fact.units and fact.dates
                    and not fact.actions and not fact.entities):
                fact = replace(fact, objects=previous.objects, actions=previous.actions,
                               entities=previous.entities, qualifiers=previous.qualifiers, roles=previous.roles,
                               negative=previous.negative, uncertain=previous.uncertain)
            yield fact
            previous = fact


def assertions(text):
    for claim in _facts(text):
        if (claim.amounts or claim.dates or claim.units or claim.causal or claim.roles or claim.actions
                or claim.entities or claim.objects or claim.negative or claim.uncertain):
            yield claim


def conflict(text, notes):
    """Return a sanitised veto reason, never a positive truth verdict."""
    sources = [fact for note in notes for fact in _facts(note)]
    for claim in assertions(text):
        if (len(claim.amounts) > 1 or len(claim.units - {"million", "crore"}) > 1
                or len(claim.actions) > 1):
            return "Ambiguous factual relationships; separate the assertions"
        if not any(source.supports(claim) for source in sources):
            return "Factual relationship not supported by a single cited clause"
        if any(source.contradicts(claim) for source in sources):
            return "Conflicting cited records for the same factual relationship"
    return None
