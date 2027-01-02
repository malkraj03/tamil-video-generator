"""Read-only retrieval from MediaWiki, public institutions and indexed journal abstracts."""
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
    "paddy winnower": ("Tamil Nadu Agricultural University: Paddy Winnower",
                       "https://agritech.tnau.ac.in/agricultural_engineering/agriengg_ape_threshing_paddy_winnower.html"),
    "peanut": ("Iowa State University Extension: Growing Peanuts in the Home Garden",
               "https://yardandgarden.extension.iastate.edu/article/1997/5-2-1997/peanuts.html"),
    "key bridge": ("NOAA: Francis Scott Key Bridge alternate channels",
                   "https://nauticalcharts.noaa.gov/updates/the-office-of-coast-surveys-ongoing-response-"
                   "to-the-francis-scott-key-bridge-disaster/"),
    "coconut": ("Library of Congress: Coconut endosperm", "https://ask.loc.gov/science/faq/308429"),
    "panama canal": ("Panama Canal Authority: Water-saving basins",
                     "https://pancanal.com/en/first-panama-canal-water-saving-basin-filled-testing-process-begins/"),
    "microirrigation": ("EPA: Microirrigation", "https://www.epa.gov/watersense/microirrigation"),
    "composting": ("EPA: Composting at home", "https://www.epa.gov/recycle/composting-home"),
    "insulation": ("Energy Star: Air sealing and insulation", "https://www.energystar.gov/saveathome/seal_insulate"),
    "cool roof": ("EPA: Cool roofs", "https://www.epa.gov/heatislands/using-cool-roofs-reduce-heat-islands"),
    "green roof": ("EPA: Green roofs", "https://www.epa.gov/heatislands/using-green-roofs-reduce-heat-islands"),
    "heat pump": ("Energy Star: Air source heat pumps", "https://www.energystar.gov/products/air_source_heat_pumps"),
    "hydraulic": ("OpenStax, Rice University: Pascal's Principle and Hydraulics",
                  "https://openstax.org/books/university-physics-volume-1/pages/14-3-pascals-principle-and-hydraulics"),
    "kallanai": ("Thanjavur District: Grand Anicut Canal",
                 "https://thanjavur.nic.in/tourist-place/grand-anicut-canal/"),
    "brihadisvara": ("Thanjavur District: Big Temple",
                     "https://thanjavur.nic.in/tourist-place/big-brihadeeshwara-temple/"),
    "kanchipuram": ("Kancheepuram District: GI silk saris",
                    "https://kancheepuram.nic.in/about-district/gi-tag-product-kancheevaram-silks-and-sarees/"),
    "parboiling": ("Tamil Nadu Agricultural University: Rice processing",
                   "https://agritech.tnau.ac.in/postharvest/pht_cereal_rice_processing.html"),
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
        words = terms(query)
        for word in [" ".join(pair) for pair in zip(words, words[1:])] + words:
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


def journal_pages(subject):
    """Retrieve abstracts, not generated summaries. Keep DOI links on a single host."""
    data = _get("https://api.openalex.org/works", search=subject, per_page=4,
                filter="type:article,is_retracted:false,has_abstract:true,language:en",
                select="title,doi,primary_location,abstract_inverted_index,is_retracted").json()
    pages = []
    for article in data["results"][:4]:
        source = (article.get("primary_location") or {}).get("source") or {}
        url = article.get("doi") or ""
        if (article.get("is_retracted") is not False or source.get("type") != "journal"
                or not re.fullmatch(r"https://doi\.org/10\.\d{4,9}/[^\s<>]+", url)
                or not article.get("title")):
            continue
        words = [(pos, word) for word, positions in (article.get("abstract_inverted_index") or {}).items()
                 for pos in positions]
        ordered = sorted(words)
        if not ordered or any(i != pos for i, (pos, _) in enumerate(ordered)):
            continue
        abstract = " ".join(word for _, word in ordered)
        if not re.search(r"retract(?:ed|ion)|withdrawn", article["title"], re.I):
            pages.append(dict(url=url, title=article["title"], scholarly=True,
                              sentences=list(sentences(abstract))))
    return pages


def short_pages(subject):
    # Use the institution's own English title to disambiguate a one-word lookup.
    if subject.casefold() in OFFICIAL:
        subject = subject + " " + OFFICIAL[subject.casefold()][0].split(": ")[-1]
    pages = fetch_pages(subject)
    if any(p.get("official") for p in pages):
        return pages
    try:
        research = journal_pages(subject)
    except (requests.RequestException, KeyError, TypeError, ValueError, AttributeError):
        record("JOURNAL_LOOKUP_UNAVAILABLE")
        return pages
    return rank_pages(research + pages, subject)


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
