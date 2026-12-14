"""
Visual Engine - sources relevant stock images for each scene.

Priority order:
  1. Pexels API  (free, 200 req/hr, high quality)
  2. Solid-color gradient fallback  (always works)

Images are cached in images/ to avoid re-downloading.
"""

import hashlib
import json
import logging
import random
import re
import shutil
from io import BytesIO
from pathlib import Path
from typing import List, Optional, Tuple

import certifi
import requests
from PIL import Image, ImageDraw
from model_routing import RouteWindow
from resilience import ContentMiss, Manager, WaitingForProvider

from config import (
    PEXELS_API_KEY, PIXABAY_API_KEY, IMAGE_DIR, STOCK_VIDEO_DIR, REQUIRE_MOTION_FOOTAGE,
    USE_AI_IMAGE_FALLBACK, VIDEO_WIDTH, VIDEO_HEIGHT,
)

logger = logging.getLogger(__name__)

_PEXELS_SEARCH = "https://api.pexels.com/v1/search"
_PEXELS_VIDEO_SEARCH = "https://api.pexels.com/videos/search"
_COMMONS_API = "https://commons.wikimedia.org/w/api.php"
_POLLINATIONS = "https://image.pollinations.ai/prompt"


# ── gradient fallback ────────────────────────────────────────

_GRADIENT_PALETTES = [
    ((10, 10, 50), (30, 20, 80)),
    ((5, 30, 25), (15, 60, 50)),
    ((40, 10, 15), (80, 20, 35)),
    ((10, 25, 55), (30, 55, 110)),
    ((30, 10, 45), (60, 25, 85)),
    ((45, 30, 5), (90, 65, 15)),
]


def _make_gradient(
    w: int, h: int,
    c1: Tuple[int, int, int],
    c2: Tuple[int, int, int],
) -> Image.Image:
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        r = int(c1[0] + (c2[0] - c1[0]) * y / h)
        g = int(c1[1] + (c2[1] - c1[1]) * y / h)
        b = int(c1[2] + (c2[2] - c1[2]) * y / h)
        draw.line([(0, y), (w, y)], fill=(r, g, b))
    return img


# ── Pexels fetcher ───────────────────────────────────────────

def _fetch_pexels(query: str, per_page: int = 5) -> Optional[Image.Image]:
    """Search Pexels and return the best-matching landscape photo."""
    if not PEXELS_API_KEY:
        return None
    try:
        resp = requests.get(
            _PEXELS_SEARCH,
            headers={"Authorization": PEXELS_API_KEY},
            params={"query": query, "per_page": per_page, "orientation": "landscape"},
            timeout=15,
        )
        resp.raise_for_status()
        photos = resp.json().get("photos", [])
        if not photos:
            return None
        photo = random.choice(photos[:3])
        img_url = photo["src"].get("large2x") or photo["src"].get("large")
        img_resp = requests.get(img_url, timeout=30)
        img_resp.raise_for_status()
        img = Image.open(BytesIO(img_resp.content)).convert("RGB")
        return img
    except Exception as e:
        logger.warning(f"Pexels fetch failed for '{query}': {e}")
        return None


def _query_variants(query: str) -> List[str]:
    q = query.lower().strip()
    variants = [query]
    stop = {
        "cinematic", "dramatic", "documentary", "style", "close", "up",
        "shot", "view", "aerial", "drone", "high", "detail", "modern",
        "dark", "moody", "tense", "intense", "sudden", "deadly",
    }
    words = [w for w in q.replace("-", " ").split() if w not in stop and len(w) > 2]
    if words:
        variants.append(" ".join(words[:8]))
        variants.append(" ".join(words[-6:]))
    return list(dict.fromkeys(v for v in variants if v))


def _fetch_wikimedia_image(query: str, width: int) -> Optional[Image.Image]:
    try:
        headers = {
            "User-Agent": "TamilVideoGenerator/1.0 (+https://github.com/malkraj03/tamil-video-generator)",
            "Api-User-Agent": "TamilVideoGenerator/1.0",
        }
        verify = certifi.where()
        for variant in _query_variants(query):
            resp = requests.get(
                _COMMONS_API,
                headers=headers,
                params={
                    "action": "query",
                    "generator": "search",
                    "gsrnamespace": 6,
                    "gsrsearch": variant,
                    "gsrlimit": 8,
                    "prop": "imageinfo",
                    "iiprop": "url|mime|size",
                    "iiurlwidth": max(width, 1280),
                    "format": "json",
                    "formatversion": 2,
                },
                timeout=20,
                verify=verify,
            )
            resp.raise_for_status()
            raw_pages = (resp.json().get("query") or {}).get("pages", [])
            pages = raw_pages.values() if isinstance(raw_pages, dict) else raw_pages
            pages = list(pages)
            pages.sort(key=lambda p: p.get("index", 999999))
            for page in pages:
                info = (page.get("imageinfo") or [None])[0] or {}
                mime = info.get("mime", "")
                if mime not in {"image/jpeg", "image/png", "image/webp"}:
                    continue
                img_url = info.get("thumburl") or info.get("url")
                if not img_url:
                    continue
                img_resp = requests.get(img_url, timeout=30, verify=verify, headers=headers)
                img_resp.raise_for_status()
                return Image.open(BytesIO(img_resp.content)).convert("RGB")
    except Exception as e:
        logger.warning(f"Wikimedia fetch failed for '{query}': {e}")
    return None


def _fetch_ai_image(query: str, width: int, height: int) -> Optional[Image.Image]:
    if not USE_AI_IMAGE_FALLBACK:
        return None
    try:
        prompt = (
            f"cinematic 3d animated scene, tamil storytelling style, dramatic lighting, "
            f"high detail, expressive characters, {query}"
        )
        url = f"{_POLLINATIONS}/{requests.utils.quote(prompt)}"
        resp = requests.get(
            url,
            params={"width": width, "height": height, "nologo": "true"},
            timeout=60,
        )
        resp.raise_for_status()
        return Image.open(BytesIO(resp.content)).convert("RGB")
    except Exception as e:
        logger.warning(f"AI image fallback failed for '{query}': {e}")
        return None


def _make_cinematic_fallback(w: int, h: int, c1, c2) -> Image.Image:
    img = _make_gradient(w, h, c1, c2).convert("RGB")
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    draw.ellipse([int(w * 0.12), int(h * 0.08), int(w * 0.88), int(h * 0.92)], fill=(255, 255, 255, 22))
    draw.rectangle([0, 0, w, int(h * 0.18)], fill=(0, 0, 0, 70))
    draw.rectangle([0, int(h * 0.82), w, h], fill=(0, 0, 0, 90))
    for _ in range(18):
        x1 = random.randint(0, w)
        y1 = random.randint(0, h)
        x2 = min(w, x1 + random.randint(80, 240))
        y2 = min(h, y1 + random.randint(8, 40))
        draw.line([(x1, y1), (x2, y2)], fill=(255, 255, 255, 18), width=1)
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    noise = Image.effect_noise((w, h), 10).convert("L")
    grain = Image.merge("RGB", (noise, noise, noise))
    return Image.blend(img, grain, 0.06)


# ── Pexels video fetcher ─────────────────────────────────────

def _pick_best_video_file(video: dict, target_w: int, target_h: int) -> Optional[str]:
    """Pick the best mp4 file from a Pexels video result.

    Prefers landscape HD mp4 files close to the target resolution.
    """
    candidates = []
    for vf in video.get("video_files", []):
        if vf.get("file_type") != "video/mp4":
            continue
        w = vf.get("width") or 0
        h = vf.get("height") or 0
        if w < target_w * 0.5 or h < target_h * 0.5:
            continue  # too small
        # Prefer landscape (w >= h) and quality 'hd'
        score = 0
        if (w >= h) == (target_w >= target_h):
            score += 1000
        if vf.get("quality") == "hd":
            score += 500
        # Closer to target aspect ratio is better
        if w and h:
            ar = w / h
            tar = target_w / target_h
            score -= abs(ar - tar) * 100
        score += min(w, 2000)  # prefer higher res up to a point
        candidates.append((score, vf))
    if not candidates:
        return None
    candidates.sort(key=lambda c: c[0], reverse=True)
    return candidates[0][1].get("link")


class FootageUnavailable(RuntimeError):
    pass


def _fetch_pexels_video(query: str, width: int, height: int,
                       per_page: int = 10, *, exclude=()) -> Optional[str]:
    """Search Pexels videos and download the best landscape clip.

    Returns the local path to the downloaded mp4, or None on failure.
    """
    if not PEXELS_API_KEY:
        return None
    try:
        resp = requests.get(
            _PEXELS_VIDEO_SEARCH,
            headers={"Authorization": PEXELS_API_KEY},
            params={
                "query": query, "per_page": per_page,
                "orientation": "portrait" if height > width else "landscape",
            },
            timeout=15,
        )
        resp.raise_for_status()
        videos = resp.json().get("videos", [])
        if not videos:
            return None

        # Try the top few videos for a usable mp4 file
        for video in videos[:5]:
            if not video.get("url") or video["url"] in exclude:
                continue
            link = _pick_best_video_file(video, width, height)
            if not link:
                continue
            vresp = requests.get(link, timeout=60)
            vresp.raise_for_status()
            # Cache by video id so we don't re-download
            vid = video.get("id", hash(link))
            out_path = STOCK_VIDEO_DIR / f"pexels_{vid}.mp4"
            if not out_path.exists():
                out_path.write_bytes(vresp.content)
            out_path.with_suffix(".json").write_text(json.dumps({
                "source": video.get("url"), "creator": video.get("user", {}).get("name"),
                "license": "https://www.pexels.com/license/", "query": query}))
            logger.info(f"Stock video for '{query}': {out_path.name} "
                        f"({len(vresp.content) / 1e6:.1f} MB)")
            return str(out_path)
        return None
    except Exception as e:
        if isinstance(e, requests.RequestException):
            raise
        logger.warning("Pexels video fetch failed (%s)", type(e).__name__)
        return None


# ── public API ───────────────────────────────────────────────

def fetch_scene_images(
    queries: List[str],
    width: int = VIDEO_WIDTH,
    height: int = VIDEO_HEIGHT,
) -> List[Path]:
    """
    For each search query, return a local image path (cached).

    Falls back to a gradient background when stock search fails.
    """
    paths: List[Path] = []
    palette_idx = 0

    for i, query in enumerate(queries):
        q_hash = hashlib.md5(query.encode()).hexdigest()[:10]
        cache_path = IMAGE_DIR / f"scene_{i:03d}_{q_hash}.jpg"

        if cache_path.exists():
            paths.append(cache_path)
            logger.debug(f"Scene {i}: cached {cache_path.name}")
            continue

        img = _fetch_pexels(query)
        if img is not None:
            logger.info(f"Scene {i}: Pexels image for '{query}'")
        if img is None:
            img = _fetch_wikimedia_image(query, width)
            if img is not None:
                logger.info(f"Scene {i}: Wikimedia image for '{query}'")
        if img is None:
            img = _fetch_ai_image(query, width, height)
            if img is not None:
                logger.info(f"Scene {i}: AI image fallback for '{query}'")
        if img is None:
            c1, c2 = _GRADIENT_PALETTES[palette_idx % len(_GRADIENT_PALETTES)]
            palette_idx += 1
            img = _make_cinematic_fallback(width, height, c1, c2)
            logger.info(f"Scene {i}: cinematic fallback")

        img = _fit_cover(img, width, height)
        img.save(cache_path, "JPEG", quality=90)
        paths.append(cache_path)

    return paths


def fetch_scene_videos(
    queries: List[str],
    width: int = VIDEO_WIDTH,
    height: int = VIDEO_HEIGHT,
    *, distinct=False,
) -> List[Optional[Path]]:
    """
    For each search query, fetch a stock video clip from Pexels (cached).

    Returns a list the same length as `queries`; entries are Path objects to
    downloaded mp4 files, or None where no video could be found. The caller
    should fall back to images for None entries.
    """
    paths: List[Optional[Path]] = []
    used = set()
    def source(path):
        return json.loads(Path(path).with_suffix(".json").read_text()).get("source")

    for i, query in enumerate(queries):
        q_hash = hashlib.md5(f"{query}:{width}x{height}".encode()).hexdigest()[:10]
        # Check cache by query hash (any matching cached clip)
        cached = sorted(STOCK_VIDEO_DIR.glob(f"scene_{i:03d}_{q_hash}*.mp4"))
        if (cached and cached[0].with_suffix(".json").is_file()
                and (not distinct or source(cached[0]) not in used)):
            paths.append(cached[0])
            if distinct:
                used.add(source(cached[0]))
            logger.debug(f"Scene {i}: cached video {cached[0].name}")
            continue
        video_path = _local_video(query, exclude=used)
        local = bool(video_path)
        providers = {name: fetch for name, key, fetch in
                     (("pexels", PEXELS_API_KEY, _fetch_pexels_video),
                      ("pixabay", PIXABAY_API_KEY, _fetch_pixabay_video)) if key}
        if not video_path and providers:
            window = RouteWindow("footage", providers)
            outage = False
            def search(name):
                nonlocal outage
                try:
                    path = providers[name](query, width, height, **({"exclude": used} if distinct else {}))
                except (requests.RequestException, FootageUnavailable):
                    outage = True
                    raise
                if not path:
                    raise ContentMiss("No matching footage")
                return path
            try:
                video_path = Manager().run("footage", window.routes, window.primary, search,
                    prefer=lambda name: window.success(name) if outage else None)
            except WaitingForProvider:
                video_path = None
        if video_path:
            # Rename to a scene-indexed cache name for reuse
            named = STOCK_VIDEO_DIR / f"scene_{i:03d}_{q_hash}.mp4"
            if Path(video_path) != named:
                shutil.copyfile(video_path, named)
            if local:
                library = json.loads((STOCK_VIDEO_DIR / "library.json").read_text())
                record = next(item for item in library if (STOCK_VIDEO_DIR / item["file"]).resolve() == Path(video_path))
                named.with_suffix(".json").write_text(json.dumps(record))
            elif Path(video_path).with_suffix(".json").exists():
                shutil.copyfile(Path(video_path).with_suffix(".json"), named.with_suffix(".json"))
            paths.append(named)
            if distinct:
                used.add(source(named))
        else:
            paths.append(None)
            logger.info(f"Scene {i}: no stock video for '{query}'")
    return paths


def _local_video(query: str, *, exclude=()) -> Optional[str]:
    """Use an explicitly described local clip, not unrelated random footage."""
    manifest = STOCK_VIDEO_DIR / "library.json"
    if not manifest.exists():
        return None
    try:
        clips = json.loads(manifest.read_text(encoding="utf-8"))
        words = set(re.findall(r"[a-z]{3,}", query.lower()))
        ranked = []
        for item in clips:
            if not item.get("license") or not item.get("source") or item["source"] in exclude:
                continue
            tags = set(re.findall(r"[a-z]{3,}", " ".join(item.get("tags", [])).lower()))
            score = len(words & tags)
            path = (STOCK_VIDEO_DIR / item["file"]).resolve()
            if (score >= 2 and STOCK_VIDEO_DIR.resolve() in path.parents
                    and path.suffix.lower() == ".mp4" and path.is_file()):
                ranked.append((score, str(path)))
        return max(ranked)[1] if ranked else None
    except (ValueError, KeyError, TypeError, OSError) as exc:
        logger.warning("Local footage manifest could not be read: %s", type(exc).__name__)
        return None


def require_motion_source():
    """Fail early rather than spend generation quota with no footage source."""
    if not (PEXELS_API_KEY or PIXABAY_API_KEY
            or (STOCK_VIDEO_DIR / "library.json").is_file()
            or any(STOCK_VIDEO_DIR.glob("scene_*.mp4"))):
        raise ValueError(
            "No motion footage source configured. Add PIXABAY_API_KEY or PEXELS_API_KEY, "
            "or a licensed stock_videos/library.json before generating."
        )


def _rank_footage_hits(query, hits):
    # A provider can return popular but unrelated clips. Prefer overlap with
    # specific subject words, not camera directions or generic reaction words.
    stop = {"close", "shot", "view", "motion", "hand", "person", "people", "footage",
            "background", "looking", "showing", "the", "and", "with"}
    def terms(value):
        return {word.removesuffix("s") for word in re.findall(r"[a-z]{3,}", value.lower())} - stop
    wanted = terms(query)
    ranked = [(len(wanted & terms(hit.get("tags") or "")), hit) for hit in hits]
    return [hit for score, hit in sorted(ranked, key=lambda pair: -pair[0]) if score]


def _fetch_pixabay_video(query: str, width: int, height: int, *, exclude=()) -> Optional[str]:
    if not PIXABAY_API_KEY:
        return None
    try:
        response = requests.get("https://pixabay.com/api/videos/", params={
            "key": PIXABAY_API_KEY, "q": query[:100], "per_page": 20,
            "safesearch": "true", "video_type": "film",
        }, timeout=20)
        response.raise_for_status()
        for hit in _rank_footage_hits(query, response.json().get("hits", [])):
            if not hit.get("pageURL") or hit["pageURL"] in exclude:
                continue
            variants = [v for v in hit.get("videos", {}).values()
                        if v.get("url") and v.get("width", 0) >= 640
                        and v.get("height", 0) >= 360 and 0 < v.get("size", 0) <= 100_000_000]
            variants.sort(key=lambda v: abs(v["width"] / v["height"] - width / height))
            for variant in variants[:1]:
                path = STOCK_VIDEO_DIR / f"pixabay_{hit['id']}_{variant['width']}.mp4"
                if not path.exists():
                    partial = path.with_suffix(".part")
                    try:
                        with requests.get(variant["url"], stream=True, timeout=60) as download:
                            download.raise_for_status()
                            size = 0
                            with partial.open("wb") as output:
                                for chunk in download.iter_content(1024 * 1024):
                                    size += len(chunk)
                                    if size > 100_000_000:
                                        raise ValueError("Footage exceeds download limit")
                                    output.write(chunk)
                        partial.replace(path)
                    finally:
                        partial.unlink(missing_ok=True)
                path.with_suffix(".json").write_text(json.dumps({
                    "source": hit.get("pageURL"), "creator": hit.get("user"),
                    "license": "https://pixabay.com/service/license-summary/",
                    "query": query,
                }, indent=2))
                return str(path)
    except Exception as exc:
        # Request exceptions can contain the API key in the URL.
        if isinstance(exc, requests.RequestException):
            raise
        logger.warning("Pixabay video lookup failed (%s)", type(exc).__name__)
    return None


def footage_manifest(paths):
    """Identify the actual footage, including clips restored under content hashes."""
    records = []
    seen = set()
    for path in paths:
        source = json.loads(path.with_suffix(".json").read_text())
        if not all(isinstance(source.get(k), str) and source[k].strip() for k in ("license", "source")):
            raise ValueError("Missing footage provenance")
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest in seen:
            raise ValueError("Repeated footage cannot substitute for a new shot")
        seen.add(digest)
        records.append(dict(source=source["source"], license=source["license"], sha256=digest))
    return records


def require_motion_coverage(paths, expected: int):
    """Fail before expensive TTS/render if any narrated shot lacks valid footage."""
    if not REQUIRE_MOTION_FOOTAGE:
        return
    from moviepy.editor import VideoFileClip
    missing = []
    for i in range(expected):
        path = paths[i] if i < len(paths) else None
        try:
            if path is None:
                raise ValueError("missing footage")
            with VideoFileClip(str(path), audio=False) as clip:
                if clip.duration < 2:
                    raise ValueError("clip too short")
                clip.get_frame(min(1, clip.duration / 2))
        except Exception:
            missing.append(i + 1)
    if missing or expected == 0:
        raise ValueError(
            f"Motion footage missing/invalid for shots {missing}. Configure PEXELS_API_KEY "
            "or PIXABAY_API_KEY, or supply matching licensed clips in stock_videos/library.json. "
            "Image-only publishing is blocked."
        )


def _fit_cover(img: Image.Image, tw: int, th: int) -> Image.Image:
    """Resize and center-crop to exactly tw x th (cover mode)."""
    iw, ih = img.size
    scale = max(tw / iw, th / ih)
    new_w, new_h = int(iw * scale), int(ih * scale)
    img = img.resize((new_w, new_h), Image.LANCZOS)
    left = (new_w - tw) // 2
    top = (new_h - th) // 2
    return img.crop((left, top, left + tw, top + th))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    test_queries = ["ancient Indian temple architecture", "Tamil Nadu landscape"]
    result = fetch_scene_images(test_queries)
    for p in result:
        print(p)
