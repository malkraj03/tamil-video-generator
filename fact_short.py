"""Standalone vertical explainer: no fiction cross-post and no clipped documentary."""
import json
from datetime import datetime

from gemini_engine import GeminiEngine, _clean_json, _generate_with_retry
from instagram_reel_engine import ReelDurationError, render_instagram_reel


def produce():
    engine = GeminiEngine()
    topic = engine.research_topic(engine.generate_topic())
    brief = """Direct one original 30-50 second Tamil-English YouTube Short, not a serial story.
Use one well-established fact about history, an invention, science or a mystery.
No unverified current events. Start on a visible puzzle; let the viewer guess;
land one accurate explanation and a light callback. No generic intros or fake quotes.
Tamil dialogue in Tamil script, English terms in English. Target 60-90 spoken words.
Use 4-6 scenes with narration, overlay_text, visual_query (visible subject/action),
visual_prompt (standalone motion shot with camera and light, no text), music and sound_effect.
Return only JSON: part_title, thumbnail_text, caption, hashtags (list), scenes (list).
Use only the supplied source-linked evidence. Distinguish event and publication dates;
if a lead is stale or uncertain, explain the grounded evergreen mechanism instead: """ + json.dumps(topic, ensure_ascii=False)

    def check(raw):
        data = json.loads(_clean_json(raw))
        if not all(data.get(k) for k in ("part_title", "caption", "hashtags")) or not 4 <= len(data["scenes"]) <= 6:
            raise ValueError("Incomplete facts Short")
        if not all(all(s.get(k) for k in ("narration", "visual_query", "visual_prompt", "overlay_text"))
                   for s in data["scenes"]):
            raise ValueError("Facts Short lacks a complete shot or spoken line")
    for attempt in range(2):
        raw = _generate_with_retry(engine.client, engine.model_name, brief,
                                   fallback_models=engine.fallback_models, validate_response=check)
        script = json.loads(_clean_json(raw))
        script["sources"] = topic["sources"]
        try:
            path = render_instagram_reel(script, datetime.now().strftime("facts_%Y%m%d_%H%M%S"), purpose="facts")
        except ReelDurationError as exc:
            if attempt:
                raise
            brief += f"\nRevise this same script. Narration measured {exc.duration:.1f}s; target 40s.\n" + raw
            continue
        script["caption"] += "\n\nSources:\n" + "\n".join(topic["sources"])
        return path, script
