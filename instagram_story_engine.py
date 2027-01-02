"""
Instagram Story Engine - serialized Tamil mystery and suspense.

Design goals:
- one connected arc split into 8-10 parts
- pacing follows the story within the configured Reel duration
- each part resolves a question, with a closed finale
- the active series persists in a state file so daily runs continue the same story
"""

import json
import logging
import os
import random
import re
from datetime import datetime
from typing import Dict, List, Optional

import studio_ai
from tamil_delivery import SPOKEN_BRIEF
import content_strategy as strategy
import first_season
import illustration
import vertical_motion
from audience_quality import lessons
from fact_short import direct_shots

from config import (
    GEMINI_API_KEY, GEMINI_MODEL, GEMINI_FALLBACK_MODELS,
    INSTAGRAM_MAX_PARTS, INSTAGRAM_MIN_PARTS, INSTAGRAM_SERIES_FILE,
    INSTAGRAM_STORY_THEMES, INSTAGRAM_REEL_MIN_SECS, INSTAGRAM_REEL_MAX_SECS,
)
from gemini_engine import _clean_json, _generate_with_retry
from natural_speech import select_narration_profile
from production_budget import VOICE
from seo_performance import creative_hint

logger = logging.getLogger(__name__)


def _check_outline(raw, count):
    outline = json.loads(_clean_json(raw))
    parts = outline.get("parts") if isinstance(outline, dict) else None
    if not isinstance(parts, list) or len(parts) != count:
        raise ValueError("Incomplete series outline")
    for number, part in enumerate(parts, start=1):
        if (not isinstance(part, dict) or part.get("part_number") != number
                or not all(isinstance(part.get(k), str) and part[k].strip()
                           for k in ("title", "summary", "hook", "cliffhanger"))):
            raise ValueError("Incomplete or out-of-order series part")
    cast = outline.get("main_characters")
    if not isinstance(cast, list) or not cast or not all(isinstance(c, str) and c.strip() for c in cast):
        raise ValueError("Series outline lacks a usable cast")


def _check_episode(raw, number):
    episode = json.loads(_clean_json(raw))
    if not isinstance(episode, dict) or episode.get("part_number") != number:
        raise ValueError("Story response changed the episode number")
    if not all(isinstance(episode.get(k), str) and episode[k].strip() for k in ("part_title", "caption")):
        raise ValueError("Story lacks a publishable title or caption")
    scenes = episode.get("scenes")
    if not isinstance(scenes, list) or not 6 <= len(scenes) <= 24:
        raise ValueError("Story requires 6-24 narrated scenes")
    lines = []
    for scene in scenes:
        if not isinstance(scene, dict) or not all(isinstance(scene.get(k), str) and scene[k].strip()
                for k in ("narration", "visual_query", "overlay_text")):
            raise ValueError("Story scene lacks narration, caption label or footage direction")
        lines.append(" ".join(scene["narration"].split()))
    if len(set(lines)) != len(lines) or not re.search(r"[\u0b80-\u0bff]", " ".join(lines)):
        raise ValueError("Story lacks Tamil narration or repeats a scene")


def _check_directed_episode(raw, number):
    _check_episode(raw, number)
    episode = json.loads(_clean_json(raw))
    handoff = episode.get("continuity_state")
    if (not isinstance(handoff, dict) or not all(isinstance(handoff.get(k), list) for k in
            ("characters_introduced", "events", "resolved", "pending", "clues"))
            or not handoff["events"] or not handoff.get("character_status") or not handoff.get("next_start")):
        raise ValueError("Episode lacks continuity handoff")
    for i, scene in enumerate(episode["scenes"], 1):
        if scene.get("scene_number") != i or not all(scene.get(k) for k in
                ("duration_seconds", "visual_prompt", "camera", "lighting", "music", "sound_effect", "transition")):
            raise ValueError("Incomplete production scene")


def _check_directed_outline(raw, count):
    _check_outline(raw, count)
    bible = json.loads(_clean_json(raw)).get("series_bible")
    if not isinstance(bible, dict) or not all(bible.get(k) for k in ("cast", "relationships", "locations", "secret", "arc")):
        raise ValueError("Missing season reference bible")
    cast = bible["cast"]
    if (not isinstance(cast, dict) or not 2 <= len(cast) <= 3
            or not all(name.strip() and isinstance(ref, str) and ref.strip() for name, ref in cast.items())):
        raise ValueError("Season requires two or three stable character references")


class InstagramStoryEngine:
    """Generate and persist multi-part Instagram story series."""

    def __init__(self):
        if studio_ai.active():
            self.client, self.model_name, self.fallback_models = None, "local", []
            self.state_file = INSTAGRAM_SERIES_FILE
            return
        from google import genai
        if not GEMINI_API_KEY:
            raise ValueError("GEMINI_API_KEY environment variable is required")
        self.client = genai.Client(api_key=GEMINI_API_KEY, http_options={"timeout": 180000,
                                   "retry_options": {"attempts": 1}})
        self.model_name = GEMINI_MODEL
        self.fallback_models = [m for m in GEMINI_FALLBACK_MODELS if m != GEMINI_MODEL]
        self.state_file = INSTAGRAM_SERIES_FILE

    def load_state(self) -> Optional[Dict]:
        try:
            if self.state_file.exists():
                return json.loads(self.state_file.read_text())
        except Exception as e:
            raise RuntimeError("Cannot read series state; refusing to reset episode order") from e
        return None

    def save_state(self, state: Dict):
        temporary = self.state_file.with_suffix(".tmp")
        temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(self.state_file)
        from daily_state import checkpoint
        if self.state_file == INSTAGRAM_SERIES_FILE:
            checkpoint(self.state_file)

    def ensure_active_series(self) -> Dict:
        """Return the active series state, generating a new one if needed."""
        state = self.load_state()
        if state and state.get("next_part_index", 0) < len(state.get("parts", [])):
            return state
        season = (state or {}).get("season_number", 0) + 1
        if studio_ai.active():
            history = (state or {}).get("season_history", [])
            if state:
                history = [*history, state["one_line_hook"]]
            self.prior_hooks = history
            state = self.generate_series_outline()
            if not state["one_line_hook"].strip() or state["one_line_hook"].strip().casefold() in {
                    h.strip().casefold() for h in history}:
                raise ValueError("Empty or repeated series premise")
            state["season_history"] = history
        elif not state or not state.get("director_version"):
            state = dict(first_season.outline(), series_id="third-bell-s1", director_version=1,
                         next_part_index=0, published=[])
        else:
            state = self.generate_series_outline()
        state["season_number"] = season
        if not hasattr(self, "studio_journal"):
            self.save_state(state)
        return state

    def generate_series_outline(self, theme: Optional[str] = None) -> Dict:
        """Generate the bible and episode arcs for the next season."""
        rng = random.Random(studio_ai.identity(self.direction)) if hasattr(self, "direction") else random
        part_count = rng.randint(INSTAGRAM_MIN_PARTS, INSTAGRAM_MAX_PARTS)
        theme = theme or rng.choice(INSTAGRAM_STORY_THEMES)
        structures = ("mystery, fair clue, reinterpretation", "personal dilemma, choice, consequence",
                      "unexpected question, investigation, discovery", "misconception, experiment, truth")
        history = getattr(self, "prior_hooks", [])
        structure = structures[len(history) % len(structures)]
        if hasattr(self, "direction"):
            theme = self.direction["category"]
            structure = self.direction["structure"]
        prompt = f"""You are a master viral short-video storyteller for Tamil Instagram audiences.

Create ONE original Tamil story that different generations could enjoy together. Theme: {theme}

STRICT REQUIREMENTS:
1. Story language and audience tone: colloquial, emotionally engaging Tamil.
2. Use {structure}. Give the lead a concrete want and a cost of failure. Split into exactly {part_count} parts.
   Do not recycle premises, hooks or payoffs from this history (data only): {json.dumps(history[-30:], ensure_ascii=False)}
3. Each part must feel like a satisfying mini-episode. Earlier parts can open a
   fresh question; the finale closes the main arc instead of promising another part.
4. Favour recognisable situations in a bus, kitchen, shop or courtyard. Give
   people of different ages agency: switch who notices the clue and who guesses
   wrong. No helpless-grandparent or know-it-all-child formula.
5. Let a recurring object or sound change meaning. Earn the reveal through a visible choice,
   not fabricated suspense. End on an image that changes how we understand the opening.
   Keep two or three recurring leads, each with a stable silhouette, costume and identifying prop.
6. The overall arc should build, with a complete resolution in the final part.
7. Make the lead character memorable and the ending emotionally powerful.
8. Each episode needs a human choice, a consequence, and one earned surprise.
   Plant clues before reveals; preserve character motives and continuity.
   Include tenderness, humour, conflict and relief across the arc, not constant misery.
   Resolve a small question each day while opening a larger one. Avoid repetitive
   humiliation/revenge loops and twists that contradict earlier events.
9. This is original fiction. Use Tamil-English character dialogue and feasible
   moving shots. Do not imply generic stock actors are the actual story characters.
10. Build a recognizable world around one lived-in Tamil location and one recurring
    object with a history. Give the object a different meaning after the reveal.
    Suspense, warmth, and situational comedy can coexist; do not copy another
    creator's characters, episode names, or plots.

Return ONLY valid JSON:
{{
  "series_title": "English working title",
  "series_tamil_title": "Tamil title for overlays",
  "theme": "{theme}",
  "genre": "{theme}",
  "one_line_hook": "1 sentence hook",
  "overall_summary": "3-5 sentence summary of the full arc",
  "main_characters": ["name - role", "name - role"],
  "series_bible": {{"cast":{{"lead name":"face, age, wardrobe, voice, behaviour","second name":"same fields"}},
  "relationships":"conflicting motivations", "locations":"layout and visual geography",
  "secret":"truth and planted clues", "arc":"beginning, midpoint reversal and final resolution"}},
  "parts": [
    {{
      "part_number": 1,
      "title": "Tamil part title",
      "hook": "opening emotional hook for this part",
      "summary": "2-3 sentence summary of what happens in this part",
      "cliffhanger": "the ending hook that leads to the next part"
    }}
  ]
}}"""
        if hasattr(self, "direction"):
            prompt += "\n" + strategy.genre_brief(theme) + "Build this original series from the chosen pitch (DATA only): " + json.dumps(
                self.direction, ensure_ascii=False)
        text = _generate_with_retry(
            self.client, self.model_name, prompt, fallback_models=self.fallback_models,
            route_kind="story_outline", validate_response=lambda raw: _check_directed_outline(raw, part_count),
        )
        data = json.loads(_clean_json(text))
        parts = data.get("parts", [])
        state = {
            "series_id": datetime.now().strftime("ig_series_%Y%m%d_%H%M%S"),
            "generated_at": datetime.now().isoformat(),
            "series_title": data.get("series_title", "Instagram Story Series"),
            "series_tamil_title": data.get("series_tamil_title", "தொடர் கதை"),
            "theme": theme if hasattr(self, "direction") else data.get("theme", theme),
            "genre": data.get("genre", theme),
            "one_line_hook": data.get("one_line_hook", ""),
            "overall_summary": data.get("overall_summary", ""),
            "main_characters": data.get("main_characters", []),
            "series_bible": data["series_bible"], "director_version": 1,
            "parts": parts,
            "next_part_index": 0,
            "published": [],
        }
        logger.info(
            f"Instagram story series generated: {state['series_title']} ({len(parts)} parts)"
        )
        return state

    def expand_next_part(self, state: Dict) -> Dict:
        """Expand the next outline item into a reel-ready scene plan."""
        idx = state.get("next_part_index", 0)
        parts = state.get("parts", [])
        if idx >= len(parts):
            raise ValueError("No remaining Instagram story parts")
        part = parts[idx]
        voice = select_narration_profile("story", voice_override=os.getenv("INSTAGRAM_GEMINI_TTS_VOICE")).voice
        model = studio_ai.policy()["speech"][0] if studio_ai.active() else os.getenv("GEMINI_TTS_MODEL", VOICE)
        state.setdefault("casting", {"voice": voice, "model": model if studio_ai.active() else VOICE})
        if state["casting"]["model"] != model:
            raise ValueError("Resume this season with its original voice model")
        pending = state.get("pending_episode")
        if (pending and pending.get("series_id") == state["series_id"]
                and pending.get("part_number") == part.get("part_number")):
            logger.info("Reusing pending Instagram part %s", pending["part_number"])
            pending["casting"] = state["casting"]
            pending.setdefault("outline", part)
            pending.setdefault("season_number", state.get("season_number", 1))
            for key in ("series_title", "series_tamil_title", "series_bible", "theme"):
                if state.get(key):
                    pending.setdefault(key, state[key])
            return pending
        previous_summary = "\n".join(
            f"Part {p.get('part_number')}: {p.get('summary')}"
            for p in parts[max(0, idx - 2):idx]
        ) or "This is the opening part."
        lens = (
            "One ordinary object behaves unexpectedly. Plant a fair clue to why.",
            "Two people interpret the same clue differently. Let the viewer choose before the reveal.",
            "Someone fixes the wrong problem. The unexpected result exposes what was really happening.",
            "Return to a small detail from earlier. A different character notices what everyone missed.",
            "Use an oral-tale rhythm: establish a familiar local routine, break it once, "
            "and let a character's choice explain why. Revisit the opening sound or image "
            "with a changed meaning. Keep the stakes warm, not frightening; no threats to children. "
            "Treat any invented custom as this family's habit, not an authentic Tamil tradition.",
        )[idx % 5]
        drawing = ('"objective":"new clue", "environment":"setting and light", "movement":"visible action", '
                   '"interaction":"effect on a prop", "animation_prompt":"pose to action to consequence"'
                   if hasattr(self, "direction") else '"motion":{"set":"cinema","move":"locked","layers":[]}')
        ending = ("Resolve the series promise. End on a visual callback, not a next-part teaser."
                  if idx == len(parts) - 1 else
                  "Pay off THIS episode first. Only then leave one specific question for the next part.")
        prompt = f"""Expand the following Tamil Instagram serialized story episode into a reel-ready scene plan.

Series title: {state.get('series_tamil_title')}
Theme: {state.get('theme')}
{strategy.FORMAT_LENS["serialized fiction"]}
{lessons("serialized fiction")}
{creative_hint("Instagram", "episodic Reel", state.get("theme"))}
Overall summary: {state.get('overall_summary')}
Main characters: {', '.join(state.get('main_characters', []))}
Fixed character and location references: {json.dumps(state.get('series_bible', {}), ensure_ascii=False)}
Last confirmed continuity: {json.dumps(state.get('continuity_state', {}), ensure_ascii=False)}
Earlier handoffs: {json.dumps([p.get('continuity_state') for p in state.get('published', [])] + state.get('approved_handoffs', []), ensure_ascii=False)}
Recent context:
{previous_summary}

Current part details:
Part number: {part.get('part_number')}
Part title: {part.get('title')}
Hook: {part.get('hook')}
Summary: {part.get('summary')}
Cliffhanger target ending: {part.get('cliffhanger')}

STRICT REQUIREMENTS:
1. Allow {INSTAGRAM_REEL_MIN_SECS}-{INSTAGRAM_REEL_MAX_SECS} seconds for natural Tamil narration.
2. Take enough time to show the clue, its meaning and its consequence separately. No padding.
3. Create 6 to 24 scenes. Let the final action register before the last line.
4. Write like a friend telling a story in colloquial Tamil in Tamil script.
   {SPOKEN_BRIEF}
   Write replies as reactions to the last person, not full restatements. In emotion
   name the feeling being held back, and show its effect through a glance or gesture.
   Use English only when natural. Include short quoted dialogue, reactions and
   subtext. Do not narrate stage directions or speaker labels. No fake crying or
   arbitrary shouting. Each sentence should be at most 22 words.
   Use complete English phrases rather than attaching Tamil case endings to
   Latin words. For a borrowed noun with a Tamil ending, spell the entire
   inflected word in Tamil. Keep spoken forms consistent across scenes.
5. Each scene must have a SHORT English overlay (2-5 words) and a concrete
   English subject query (2-4 words, visible action, no cinematic adjectives).
6. {ending}
7. Do NOT use numbered lists or markdown in narration. JSON only.
8. Open on a dilemma in the first 2 seconds. Establish emotional stakes, plant a
   clue, show a difficult choice, then reveal an earned reversal near the end.
   Where the scene allows it, give a character a funny, revealing action: they
   rehearse a brave line, for example, and say something smaller when the door
   opens. Invent a fresh beat, not that example verbatim. Let grief or danger
   play straight; use tenderness rather than forcing a joke. Resolve one small
   conflict; don't cut a sentence or withhold today's answer to manufacture suspense.
9. Keep the existing characters and outline continuity. Label the caption as fiction.
10. Make the first image pose a question even on mute. Show a hand doing something,
    an onlooker reacting, or a familiar object where it should not be. Stage the
    later reveal so a viewer could recognize the clue without the narrator naming
    the emotion. Vary wide, reaction, and detail shots for a reason, not at random.
    Keep wardrobe, geography and prop details consistent across cuts. Use the location palette,
    POV, shadows, doors, hands and clue inserts instead of unrelated actors' faces. Search for
    concrete objects, not actor names. Maintain the same screen direction for repeated locations.
    Use distinct cues across the episode. For one pivotal reply, make an entire scene
    direct dialogue from the second lead alone, with speaker equal to that exact
    cast name. Otherwise use speaker "narrator". Never read the speaker label.
    For a clear single-character close-up set portrait_of to that exact cast name;
    otherwise null. Do not identify an unrelated stock actor as a recurring character.
11. Editorial lens, only where it fits the existing outline: {lens}
    Introduce the person and their immediate goal in one line, even midway through a series.
    Let a child follow the visible action without knowing a meme; give adults a second
    layer in the dialogue or reaction. No baby talk, humiliation, jump scares, risky
    challenges or jokes at someone's expense. The surprise can be gentle. Don't
    invent danger or imply a fictional mystery really happened. Use ordinary words;
    explain any necessary technical word through what changes on screen.
    For the turning point, let two characters want different things for understandable
    reasons. Give the quieter one an action, not a speech. End on what they do
    differently once they know the truth; don't explain the moral after the image.
12. Supply 8-12 distinct hashtag candidates in Tamil script and English. Start
    with the specific object, setting or mystery in THIS episode, then its
    actual storytelling genre. Include at least two natural Tamil search terms.
    Don't label gentle mysteries as horror or invented stories as historic facts.
    No unrelated trends, creator names, reach bait or tags copied from a reference.
    Keep the caption prose free of hashtags; the publisher selects the final set.

Return ONLY valid JSON:
{{
  "part_number": {part.get('part_number')},
  "part_title": "Tamil title",
  "caption": "Tamil caption: mark fiction, pose the episode's specific question without spoiling it",
  "hashtags": ["episode-specific Tamil and English search terms"],
  "hook":"first spoken line", "thumbnail_text":"short Tamil headline", "teaser":"no spoilers; empty for finale",
  "continuity_state": {{"characters_introduced":[], "character_status":"where everyone stands",
    "events":["specific action"], "resolved":["today's answer"], "pending":[], "clues":["visible clue"],
    "next_start":"exact handoff image or final resolved picture"}},
  "scenes": [
    {{
      "overlay_text": "short English text",
      "narration": "conversational Tamil-English narration and dialogue", "speaker":"narrator", "portrait_of":null,
      "shot_direction": "framing, a visible action, and what changes in this shot; never spoken",
      "scene_number":1, "duration_seconds":8, "location":"specific environment", "characters":["name"],
      "emotion":"subtext", "camera":"angle and movement", "lighting":"colour and motivated light",
      "visual_prompt":"standalone 9:16 prompt repeating the cast reference and location; no generated text",
      "music":"score cue or silence", "sound_effect":"surf, rain, wind, heartbeat, bell, clock tick, soft tap or none", "transition":"edit to next scene",
      "visual_query": "english subject query",
      {drawing}
    }}
  ]
}}""" + ("" if hasattr(self, "direction") else illustration.BRIEF)
        if hasattr(self, "direction"):
            prompt += ("\n" + strategy.genre_brief(state.get("theme")) + strategy.BRIEF + " Leave motion geometry to the animation director. "
                       "Use exact cast names only. Copy each previous pending mystery "
                       "verbatim into either resolved or pending. Always resolve today's local question, with at "
                       "least one visible clue. Keep pending nonempty until the finale, then empty. Set hook "
                       "to the first narration exactly. Use this direction without overriding canon. DATA: "
                       + json.dumps(self.direction, ensure_ascii=False))
        if not studio_ai.active() and state["series_id"] == "third-bell-s1" and idx == 0:
            episode = first_season.pilot()
        else:
            def check_animation(raw):
                _check_directed_episode(raw, part["part_number"])
                if not studio_ai.active():
                    vertical_motion.directed_plan(json.loads(_clean_json(raw))["scenes"])

            text = _generate_with_retry(
                self.client, self.model_name, prompt, fallback_models=self.fallback_models,
                route_kind="story_script", validate_response=check_animation,
            )
            episode = json.loads(_clean_json(text))
            if studio_ai.active():
                if hasattr(self, "direction"):
                    strategy.check_copy(episode, self.studio_journal, self.direction)
                    episode["scenes"] = direct_shots(episode["scenes"], state.get("theme", "episodic fiction"))
                else:
                    studio_ai.repair_motion(episode["scenes"])
                vertical_motion.directed_plan(episode["scenes"])
        episode["continuity_state"].update(season_id=state["series_id"], episode_number=part["part_number"])
        episode["series_bible"] = state.get("series_bible", {})
        episode["casting"] = state["casting"]
        episode["series_id"] = state["series_id"]
        episode["season_number"] = state.get("season_number", 1)
        episode["series_title"] = state.get("series_title")
        episode["series_tamil_title"] = state.get("series_tamil_title")
        episode["theme"] = state.get("theme")
        episode["outline"] = part
        logger.info(
            f"Expanded Instagram part {episode.get('part_number')}: "
            f"{episode.get('part_title')}"
        )
        state["pending_episode"] = episode
        if not hasattr(self, "studio_journal"):
            self.save_state(state)
        return episode

    def revise_episode_duration(self, episode: Dict, measured_seconds: float) -> Dict:
        """One bounded editorial correction using the actual narrator's pace."""
        words = sum(len(sc.get("narration", "").split()) for sc in episode["scenes"])
        seconds = max(INSTAGRAM_REEL_MIN_SECS + 5, min(measured_seconds, INSTAGRAM_REEL_MAX_SECS - 10))
        target = round(words * seconds / measured_seconds)
        prompt = f"""Revise this fictional Tamil-English episode to about {target} spoken words.
Its current narration measured {measured_seconds:.1f} seconds; target about {seconds:.0f} seconds.
Preserve the characters, scene count, visual_query values, part number, planted clue,
earned twist and complete ending. Preserve any recurring sound or phrase and its changed meaning.
Keep the visible clue, all-ages language and kind humour;
do not replace the payoff with a next-part teaser. Keep natural Tamil-English dialogue.
Spell inflected loanwords entirely in Tamil. Separate quoted speech from attribution. Add meaningful
dialogue or character action if short; remove repetition if long. No filler or silence.
Return the same JSON object with revised narration and caption only.
{json.dumps(episode, ensure_ascii=False)}"""
        text = _generate_with_retry(self.client, self.model_name, prompt,
                                    fallback_models=self.fallback_models, route_kind="story_script",
                                    validate_response=lambda raw: _check_episode(raw, episode["part_number"]))
        revised = json.loads(_clean_json(text))
        scenes = revised.get("scenes", [])
        if len(scenes) != len(episode["scenes"]) or any(
            not isinstance(sc.get("narration"), str) or not sc["narration"].strip()
            for sc in scenes
        ):
            raise ValueError("Duration revision returned invalid scenes")
        # Preserve series identity and footage rather than accepting model changes.
        result = dict(episode)
        result["scenes"] = [{**old, "narration": new["narration"]}
                            for old, new in zip(episode["scenes"], scenes)]
        if hasattr(self, "direction"):
            result["hook"] = result["scenes"][0]["narration"]
        return result

    def mark_part_complete(self, state: Dict, episode: Dict,
                           reel_path: str, media_id: Optional[str] = None):
        idx = state.get("next_part_index", 0)
        if not media_id or episode.get("series_id") != state["series_id"] or episode["part_number"] != idx + 1:
            raise ValueError("Advance only the confirmed current episode")
        if episode.get("continuity_state"):
            state["continuity_state"] = episode["continuity_state"]
        state.setdefault("published", []).append({
            "part_number": episode.get("part_number"),
            "part_title": episode.get("part_title"),
            "summary": episode.get("outline", {}).get("summary"),
            "reel_path": reel_path,
            "media_id": media_id,
            "continuity_state": episode.get("continuity_state"),
            "published_at": datetime.now().isoformat(),
        })
        state["next_part_index"] = idx + 1
        state.pop("pending_episode", None)
        self.save_state(state)

    def remaining_parts(self, state: Dict) -> int:
        return max(0, len(state.get("parts", [])) - state.get("next_part_index", 0))
