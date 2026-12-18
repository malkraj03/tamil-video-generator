"""Read-only evergreen reference route. Evidence text and URLs come from MediaWiki, not a model."""
import json
import re
from html.parser import HTMLParser

import requests

from release_diagnostics import record, safe_text
from resilience import RejectedOutput


class InsufficientResearch(RejectedOutput):
    pass


class Abstained(InsufficientResearch):
    pass


class InvalidSelection(RejectedOutput):
    pass


def terms(text):
    stop = set("is are was were this that the why what when how does did can for from with into and about work works".split())
    return list(dict.fromkeys(w for w in re.findall(r"\w+", text.casefold()) if len(w) > 1 and w not in stop))


def queries(topic):
    words = terms(topic)
    entity = " ".join(words[:3]) or topic[:160]
    mechanism = " ".join(words[-3:])
    variants = {}
    for phrase in (topic[:200], entity, mechanism, entity + " mechanism",
                   (mechanism or entity) + " history", entity + " process"):
        if phrase.strip():
            variants.setdefault(phrase.casefold(), phrase)
    return list(variants.values())[:4]


def fingerprint(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def rank_pages(pages, question):
    wanted = set(terms(question))
    seen, titles, ranked, merged = set(), set(), [], {}
    for page in pages:
        merged.setdefault(page["url"], dict(page, sentences=[]))["sentences"].extend(page["sentences"])
    for page in merged.values():
        title = fingerprint(page["title"])
        if title in titles:
            continue
        titles.add(title)
        score = len(wanted.intersection(terms(title)))
        passages = []
        for text in page["sentences"]:
            key = fingerprint(text)
            hits = len(wanted.intersection(terms(text)))
            if key in seen or not (score or hits):
                continue
            seen.add(key)
            passages.append((hits, text))
        if passages:
            passages.sort(key=lambda item: -item[0])
            ranked.append((bool(page.get("official")), score + passages[0][0],
                           dict(page, sentences=[text for _, text in passages[:7]])))
    ranked.sort(key=lambda item: item[:2], reverse=True)
    return [page for _, _, page in ranked[:14]]


def sentences(extract):
    for line in extract.splitlines():
        if line.startswith("=="):
            continue
        for text in re.split(r"(?<=[.!?])\s+", line.strip()):
            if 40 <= len(text) <= 650 and text.endswith((".", "!", "?")) and not re.search(
                    r"(?:\b(?:Dr|Mr|Mrs|Prof|St|e\.g|i\.e)|\b[A-Z])\.$", text):
                yield text


class Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        if tag == "p":
            self.current = []

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)

    def handle_endtag(self, tag):
        if tag == "p" and self.current is not None:
            self.lines.append("".join(self.current))
            self.current = None


# Only fixed public endpoints, never URLs supplied by a model or a retrieved document.
OFFICIAL = {
    "tides": ("NOAA: What are tides?", "https://oceanservice.noaa.gov/facts/tides.html"),
    "ocean": ("NOAA: Why is the ocean salty?", "https://oceanservice.noaa.gov/facts/whysalty.html"),
    "moon": ("NASA: Moon Facts", "https://science.nasa.gov/moon/facts/"),
    "sun": ("NASA: Sun Facts", "https://science.nasa.gov/sun/facts/"),
    "mars": ("NASA: Mars Facts", "https://science.nasa.gov/mars/facts/"),
}


def _get(url, **params):
    response = requests.get(url, params=params, headers={
        "User-Agent": "TamilVideoGenerator/1.0 (https://github.com/malkraj03/tamil-video-generator)"},
        timeout=10, allow_redirects=False)
    response.raise_for_status()
    return response


def _wiki(**params):
    data = _get("https://en.wikipedia.org/w/api.php", action="query", format="json", **params).json()
    if "error" in data:
        raise requests.RequestException("MediaWiki query unavailable")
    return data.get("query", {}).get("pages", {}).values()


def numbered_pages(pages):
    return [{"title": page["title"], "url": page["url"], "sentences": [
        {"id": [i, j], "text": text} for j, text in enumerate(page["sentences"])]}
        for i, page in enumerate(pages)]

def fetch_pages(query, *, expanded=False, question=None):
    variants = queries(query)[2:4] if expanded else queries(query)[:2]
    candidates, pages, failures = {}, [], 0
    for variant in variants:
        try:
            hits = _wiki(generator="search", gsrsearch=variant, gsrnamespace=0, gsrlimit=8,
                         prop="extracts|pageprops", exintro=1, explaintext=1, exlimit=8, ppprop="disambiguation")
        except requests.RequestException:
            failures += 1
            continue
        for page in sorted(hits, key=lambda p: p.get("index", 99)):
            if page.get("ns") == 0 and type(page.get("pageid")) is int and "disambiguation" not in page.get("pageprops", {}):
                candidates.setdefault(page["pageid"], page)
    if failures == len(variants):
        record("RESEARCH_PROVIDER_UNAVAILABLE", original_query=safe_text(query))
        raise requests.RequestException("No MediaWiki response")
    if not expanded:
        for word in terms(query):
            if word not in OFFICIAL:
                continue
            title, url = OFFICIAL[word]
            try:
                parser = Paragraphs()
                parser.feed(_get(url).text)
                pages.append(dict(title=title, url=url, official=True,
                                  sentences=list(sentences("\n".join(parser.lines)))))
            except requests.RequestException:
                pass
            break
    for i, (ident, page) in enumerate(candidates.items()):
        extract = page.get("extract", "")
        # TextExtracts allows only one non-intro extract per request.
        if i < 4:
            try:
                full = next(iter(_wiki(pageids=ident, prop="extracts", explaintext=1, exchars=8000)), {})
                extract = full.get("extract") or extract
            except requests.RequestException:
                pass
        pages.append(dict(title=page["title"], url=f"https://en.wikipedia.org/?curid={ident}",
                          sentences=list(sentences(extract))))
    ranked = rank_pages(pages, question or query)
    record("RETRIEVED", original_query=safe_text(query), expanded_queries=[safe_text(q) for q in variants],
           pages_retrieved=len(pages), usable_sentences=sum(len(p["sentences"]) for p in ranked))
    return ranked


def select_notes(raw, pages):
    try:
        pairs = json.loads(raw)
    except ValueError:
        raise InvalidSelection("Evidence selection was not JSON") from None
    if pairs == []:
        raise Abstained("Selector abstained: retrieved passages do not support the lead")
    if not isinstance(pairs, list):
        raise InvalidSelection("Evidence selection must be an array")
    if not 4 <= len(pairs) <= 8:
        error = InsufficientResearch if len(pairs) < 4 else InvalidSelection
        raise error(f"Evidence selection needs 4-8 passages; received {len(pairs)}")
    notes, urls = [], []
    for pair in pairs:
        if not isinstance(pair, list) or len(pair) != 2 or not all(type(i) is int and i >= 0 for i in pair):
            raise InvalidSelection("Invalid evidence coordinates")
        p, s = pair
        if p >= len(pages) or s >= len(pages[p]["sentences"]):
            raise InvalidSelection("Evidence does not exist in retrieved source")
        page = pages[p]
        text = page["sentences"][s]
        if fingerprint(text) in [fingerprint(n["note"]) for n in notes]:
            raise InvalidSelection("Repeated evidence")
        notes.append({"note": text, "title": page["title"], "sources": [page["url"]]})
        urls.append(page["url"])
    if len(set(urls)) < 2 or len({fingerprint(n["title"]) for n in notes}) < 2:
        raise InsufficientResearch("All selected evidence came from one page")
    return {"evidence": notes, "sources": list(dict.fromkeys(urls)), "research_method": "retrieved evergreen extracts"}


def check_selection(raw, pages):
    try:
        select_notes(raw, pages)
    except InsufficientResearch:
        # Abstentions and sparse selections are not provider failures.
        return
