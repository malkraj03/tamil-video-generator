"""Read-only evergreen reference route. Evidence text and URLs come from MediaWiki, not a model."""
import json
import re

import requests

from resilience import RejectedOutput


def numbered_pages(pages):
    return [{"title": page["title"], "sentences": [
        {"id": [i, j], "text": text} for j, text in enumerate(page["sentences"])]}
        for i, page in enumerate(pages)]

def fetch_pages(query):
    response = requests.get("https://en.wikipedia.org/w/api.php", params={
        "action": "query", "format": "json", "generator": "search", "gsrsearch": query,
        "gsrnamespace": 0, "gsrlimit": 6, "prop": "extracts|pageprops", "exintro": 1,
        "explaintext": 1, "exlimit": 6, "ppprop": "disambiguation",
    }, headers={"User-Agent": "TamilVideoGenerator/1.0 (https://github.com/malkraj03/tamil-video-generator)"}, timeout=12)
    response.raise_for_status()
    pages = []
    for page in response.json().get("query", {}).get("pages", {}).values():
        if page.get("ns") != 0 or type(page.get("pageid")) is not int or "disambiguation" in page.get("pageprops", {}):
            continue
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", page.get("extract", ""))
                     if 40 <= len(s.strip()) <= 900 and s.strip()[-1:] in ".!?"][:8]
        if sentences:
            pages.append(dict(title=page["title"], url=f"https://en.wikipedia.org/?curid={page['pageid']}", sentences=sentences))
    return pages


def select_notes(raw, pages):
    try:
        pairs = json.loads(raw)
    except ValueError:
        raise RejectedOutput("Evidence selection was not JSON") from None
    if pairs == []:
        raise RejectedOutput("Selector abstained: retrieved passages do not support the lead")
    if not isinstance(pairs, list):
        raise RejectedOutput("Evidence selection must be an array")
    if not 4 <= len(pairs) <= 8:
        raise RejectedOutput(f"Evidence selection needs 4-8 passages; received {len(pairs)}")
    notes, urls = [], []
    for pair in pairs:
        if not isinstance(pair, list) or len(pair) != 2 or not all(type(i) is int and i >= 0 for i in pair):
            raise RejectedOutput("Invalid evidence coordinates")
        p, s = pair
        if p >= len(pages) or s >= len(pages[p]["sentences"]):
            raise RejectedOutput("Evidence does not exist in retrieved source")
        page = pages[p]
        text = page["sentences"][s]
        if text in [n["note"] for n in notes]:
            raise RejectedOutput("Repeated evidence")
        notes.append({"note": text, "sources": [page["url"]]})
        urls.append(page["url"])
    if len(set(urls)) < 2:
        raise RejectedOutput("All selected evidence came from one page")
    return {"evidence": notes, "sources": list(dict.fromkeys(urls)), "research_method": "encyclopedia extracts"}


def check_selection(raw, pages):
    # An explicit abstention is valid model output, not a reason to shop for a more permissive answer.
    if not re.fullmatch(r"\[\s*\]", raw.strip()):
        select_notes(raw, pages)
