"""Keep acting decisions separate from the approved subtitle text."""
import re

SPOKEN_BRIEF = """Write the exact words a person would say to one listener, not a written
sentence that the voice actor must convert. Use broadly understood everyday Tamil Nadu
speech. For example, in a familiar conversation prefer 'எங்க இருக்க?' to 'நீ எங்கே இருக்கிறாய்?'
and 'அப்பா, அதைப் பாருங்க!' to 'அப்பா, அங்கே பாருங்கள்!'. Choose respect and familiarity
by relationship and keep them consistent. Don't copy these examples, force regional slang,
add filler or end every line with a question. Let a short reaction interrupt a longer thought.
Keep names, units, numbers, uncertainty and negation precise. Write captions from this same read."""

EXPLAINER_BRIEF = SPOKEN_BRIEF + """
Sound like someone showing a friend how a real object works, not reading a list of facts.
Use one consistent, respectful conversational register. Say the familiar workshop word first.
Start with the snag, not an invitation to watch, a greeting or a promise of a later answer.
Example rhythm only: 'தண்ணி வரலையா? மோட்டார் ஓடுது. ஆனா குழாய்க்குள்ள காத்து இருக்கு.'
Use the picture for the obvious action and the voice for the hidden reason. Let the picture answer before
you name the part. Viewers won't see subtitles. Say the essential contrast, units, safety warnings
and limits aloud. Replace 'as you can see' with what to track and what would change. Avoid
engagement requests and end on a useful observation. Prefer a familiar description before
the technical term. Carry one thought across cuts; don't restart with இப்போ, பாருங்க or
அடுத்து on every shot. Use clear spoken endings, not exaggerated phonetic spellings.
No invented dialogue, fictional stakes, trivia lists, or dramatic reactions. Show what moves,
what stops it, why that solves a real problem and one trade-off or limit supported by evidence."""

DEMONSTRATOR = ("One Tamil Nadu speaker showing a friend a working model. Start in the middle of "
                "the problem. Light, quick setup; slow slightly on the unexpected constraint. "
                "Link the cause to the result in one breath. Relax into the answer, no sales pitch. ")


def scene_intent(scene, text):
    """Translate subtext into an allowlisted performance cue, never a spoken instruction."""
    mood = intent(text, scene.get("section", ""))
    if mood in ("explain", "tender", "suspense"):
        return mood
    note = str(scene.get("emotion", "")).casefold()
    for pattern, choice in (
        (r"grief|sadness|loss|regret|tender|longing|சோகம்|ஏக்கம்", "tender"),
        (r"fear|anxious|dread|unease|suspense|பயம்|பதற்றம்", "suspense"),
        (r"relief|reassur|நிம்மதி", "resolve"),
        (r"teasing|deadpan|amused|கிண்டல்", "wry"),
        (r"astonish|surprise|வியப்பு", "discover"),
    ):
        if re.search(pattern, note):
            return choice
    if mood == "connect":
        return {"surprise": "discover", "callback": "wry", "payoff": "resolve",
                "curiosity": "notice"}.get(scene.get("beat"), mood)
    return mood


def intent(line, section=""):
    if re.search(r"இறந்து|உயிரிழ|உயிருடன் இல்லை|உயிரோட இல்ல|பிரிவு|இழந்த|கண்ணீர்|விட்டுப் போய்", line):
        return "tender"
    if re.search(r"இருட்டு|பயம்|நடுங்க|திடீரென்று|சத்தம் கேட்ட|பேசவே இல்ல", line):
        return "suspense"
    if section.casefold() == "conclusion" and not line.rstrip().endswith("?"):
        return "resolve"
    if line.rstrip().endswith("?"):
        return "invite"
    if re.search(r"\d|லிட்டர்|மீட்டர்|சதவீதம்|அழுத்தம்|வால்வு", line):
        return "explain"
    if line.rstrip().endswith("!"):
        return "discover"
    if "பாருங்க" in line or "கவனி" in line:
        return "notice"
    return "connect"


def reading(line, mood):
    """Use only existing word boundaries; no English stage directions in Tamil audio."""
    original = line
    if mood in ("tender", "suspense") and "..." not in line and len(line.split()) >= 5:
        line = re.sub(r"(?<!\d), (?=\S)", "... ", line, count=1)
    if mood == "explain":
        line = line.replace(" அதாவது ", "... அதாவது ").replace("....", "...")
    if re.sub(r"[.,]", "", original) != re.sub(r"[.,]", "", line):
        raise ValueError("Delivery changed the spoken words")
    return line


def direction(mood):
    return {
        "wry": "An understated, amused reply. Hold a beat before the last word and land it dryly.",
        "tender": "Quiet, close and warm. Slow down slightly; soften the final syllables without trailing off.",
        "suspense": "A restrained low register. A short breath before the clue, then articulate it clearly.",
        "invite": "A curious, quick question to someone nearby. Stress the question word, then listen.",
        "resolve": "Warm and unhurried. Let the final image land with a gentle falling cadence.",
        "explain": "Calm, precise articulation. Separate quantities from the next clause.",
        "discover": "A smile in the voice and a single surprised accent, not a shout.",
        "notice": "Lean in slightly, drawing attention to one visible detail.",
        "connect": "Relaxed conversational Tamil, connecting the thought to the next line.",
    }[mood]
