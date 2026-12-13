"""
Trend Research - discovers what Tamil audiences are actively searching for
on YouTube, so topic selection is data-driven instead of random.

Uses Google/YouTube's free autocomplete suggestion endpoint (no API key,
no quota). This surfaces real search demand, which improves discoverability
and helps the channel rank for queries people actually type.

Public API:
    get_youtube_suggestions(query) -> List[str]
    get_trending_topics(category, num_seeds) -> List[str]
"""

import json
import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import List

import requests

logger = logging.getLogger(__name__)

_SUGGEST_URL = "https://suggestqueries.google.com/complete/search"
_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; TamilVideoGenerator/1.0)"}


def fresh_india_searches():
    """Return timely topic leads, not news sources or evidence of a claim."""
    try:
        response = requests.get("https://trends.google.com/trending/rss",
                                params={"geo": "IN"}, headers=_HEADERS, timeout=6)
        response.raise_for_status()
        items = ET.fromstring(response.content).findall("./channel/item")
    except (requests.RequestException, ET.ParseError):
        logger.warning("India trends feed unavailable; using category suggestions")
        return []
    now = datetime.now(timezone.utc)
    leads = []
    for item in items:
        title = " ".join(item.findtext("title", "").split())
        try:
            age = now - parsedate_to_datetime(item.findtext("pubDate", ""))
        except (ValueError, TypeError, OverflowError):
            continue
        if timedelta(0) <= age <= timedelta(days=2) and 1 < len(title) <= 100 and title not in leads:
            leads.append(title)
    return leads[:12]

# Seed keywords per content category to probe for search demand.
# Mixed English + Tamil romanisation so we capture both audiences.
_CATEGORY_SEEDS = {
    "Tamil History": ["tamil history", "tamil king history", "tamilnadu history",
                      "tamil history stories"],
    "Indian History": ["indian history", "india history mystery",
                       "ancient india facts", "indian kings history"],
    "World History": ["world history", "ancient civilization",
                      "world history mystery", "history facts"],
    "Science Facts": ["science facts", "amazing science facts",
                      "science mystery", "space facts"],
    "Technology & AI": ["artificial intelligence", "future technology",
                        "ai facts", "technology mystery"],
    "Space & Astronomy": ["space facts", "universe mystery",
                          "space exploration", "black hole"],
    "Psychology": ["psychology facts", "human psychology",
                   "mind tricks", "psychology mystery"],
    "Engineering Marvels": ["engineering marvels", "mega structures",
                            "engineering facts", "ancient engineering"],
    "Trending Topics": ["trending news", "viral facts",
                        "trending mystery", "latest discovery"],
    "Unknown & Surprising Facts": ["unknown facts", "surprising facts",
                                    "mind blowing facts", "hidden facts"],
    "Mysteries & Unsolved Cases": ["unsolved mystery", "unsolved cases",
                                   "mystery stories", "real mystery"],
}


def _parse_suggest_response(text: str) -> List[str]:
    """Parse the JSONP-style response from the suggest endpoint.

    Response looks like:
        window.google.ac.h(["query",[["suggestion 1",0,[...]],[...]]])
    """
    # Strip the JSONP wrapper to get the raw JSON array
    m = re.search(r"\[.*\]", text, re.DOTALL)
    if not m:
        return []
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list) or len(data) < 2 or not isinstance(data[1], list):
        return []
    suggestions = []
    for item in data[1]:
        phrase = item[0] if isinstance(item, list) and item else item
        if isinstance(phrase, str) and phrase.strip():
            suggestions.append(phrase.strip())
    return suggestions


def get_youtube_suggestions(query: str, hl: str = "en") -> List[str]:
    """Return YouTube autocomplete suggestions for a query (free, no key)."""
    try:
        resp = requests.get(
            _SUGGEST_URL,
            params={"client": "youtube", "ds": "yt", "q": query,
                    "output": "json", "hl": hl, "gl": "IN"},
            headers=_HEADERS, timeout=10,
        )
        resp.raise_for_status()
        return _parse_suggest_response(resp.text)
    except Exception as e:
        logger.debug(f"Suggest failed for '{query}': {e}")
        return []


def get_google_suggestions(query: str, hl: str = "ta") -> List[str]:
    try:
        resp = requests.get(_SUGGEST_URL, params={"client": "firefox", "q": query,
                            "hl": hl, "gl": "IN"}, headers=_HEADERS, timeout=6)
        resp.raise_for_status()
        return _parse_suggest_response(resp.text)
    except requests.RequestException:
        return []


def get_trending_topics(category: str, num_seeds: int = 4) -> List[str]:
    """Gather real search-demand suggestions for a content category.

    Probes several seed keywords, collects suggestions, and returns a
    deduplicated list of phrases people are actually searching for.
    """
    seeds = _CATEGORY_SEEDS.get(category, [category.lower()])
    seen = set()
    all_suggestions: List[str] = []
    for seed in seeds[:num_seeds]:
        for s in get_youtube_suggestions(seed):
            s = s.strip()
            if s and s.lower() not in seen and len(s) > 3:
                seen.add(s.lower())
                all_suggestions.append(s)
    # Also try a Tamil-language probe for Tamil categories
    if "Tamil" in category:
        for s in get_youtube_suggestions(category.lower(), hl="ta"):
            s = s.strip()
            if s and s.lower() not in seen and len(s) > 3:
                seen.add(s.lower())
                all_suggestions.append(s)

    logger.info(f"Trend research for '{category}': {len(all_suggestions)} "
                f"search-demand phrases")
    return all_suggestions


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    for cat in ["Tamil History", "Space & Astronomy", "Mysteries & Unsolved Cases"]:
        print(f"\n=== {cat} ===")
        for t in get_trending_topics(cat)[:8]:
            print(f"  - {t}")
