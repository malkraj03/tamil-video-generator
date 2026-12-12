"""Build bounded platform descriptions from each episode's own discovery tags."""
import re
import unicodedata

from trend_research import get_youtube_suggestions


def search_ranked_keywords(keywords):
    """Promote existing episode tags echoed by autocomplete, never unrelated queries."""
    if not isinstance(keywords, (tuple, list)):
        return []
    candidates = [k for k in keywords if isinstance(k, str) and k.strip()]

    def normalized(text):
        return "".join(c for c in unicodedata.normalize("NFC", text).casefold()
                       if unicodedata.category(c)[0] in "LMN")

    phrases = set()
    for seed in candidates[:2]:
        query = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", seed.strip().lstrip("#"))[:80]
        language = "ta" if re.search(r"[\u0b80-\u0bff]", query) else "en"
        phrases.update(normalized(s) for s in get_youtube_suggestions(query, hl=language)
                       if isinstance(s, str))
    # Exact phrase matches only: "cassette player repair" is not a recording tutorial.
    return sorted(candidates, key=lambda tag: normalized(tag) not in phrases)


def discovery_copy(description, suggestions, *, fiction=False, shorts=False):
    inline = re.findall(r"(?<!\S)#([^\s#]+)", description)
    body = re.sub(r"(?<!\S)#[^\s#]+", "", description).strip()
    tags = []
    seen = set()
    defaults = ["TamilStories", "தமிழ்கதை"] if fiction else ["TamilFacts", "தமிழ்அறிவோம்"]
    for phrase in [*(suggestions if isinstance(suggestions, (list, tuple)) else []), *inline, *defaults]:
        if not isinstance(phrase, str):
            continue
        tag = "".join(c for c in unicodedata.normalize("NFC", phrase)
                      if unicodedata.category(c)[0] in "LMN")
        if (not tag or len(tag) > 40 or tag.casefold() in seen
                or tag.casefold() in {"viral", "trending", "fyp", "shorts", "reels", "explorepage",
                                     "viralreels", "tamilreels", "followforfollow", "likeforlike"}):
            continue
        seen.add(tag.casefold())
        tags.append(tag)

    def format_for(selected, limit):
        suffix = " ".join("#" + tag for tag in selected)
        return body[:limit-len(suffix)-2].rstrip() + "\n\n" + suffix

    ig_tags = tags[:5]
    if not any(re.search(r"[\u0b80-\u0bff]", t) for t in ig_tags):
        tamil = next((t for t in tags[5:] if re.search(r"[\u0b80-\u0bff]", t)), None)
        if tamil:
            ig_tags[-1] = tamil
    yt_tags = tags[:10] + (["Shorts"] if shorts else [])
    return dict(description=format_for(yt_tags, 5000),
                instagram_caption=format_for(ig_tags, 2200), tags=yt_tags)
