"""Build bounded platform descriptions from each episode's own discovery tags."""
import re
import unicodedata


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
                or tag.casefold() in {"viral", "trending", "fyp", "shorts", "reels"}):
            continue
        seen.add(tag.casefold())
        tags.append(tag)

    def format_for(selected, limit):
        suffix = " ".join("#" + tag for tag in selected)
        return body[:limit-len(suffix)-2].rstrip() + "\n\n" + suffix

    yt_tags = tags[:7] + (["Shorts"] if shorts else [])
    return dict(description=format_for(yt_tags, 5000),
                instagram_caption=format_for(tags[:5], 2200), tags=yt_tags)
