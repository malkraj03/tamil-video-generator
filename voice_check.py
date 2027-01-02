"""In-memory Tamil pronunciation probes. No samples, no uploads, no voice approval."""
import base64
import json

import studio_ai
from natural_speech import GeminiNarrator, delivery_style
from speech_verification import spoken_tokens

PROBES = (
    ("Hook", "இது எப்படி வேலை செய்கிறது?"),
    ("Deep Dive", "ஒரு முறை அல்ல. இரண்டு முறை ஒளி தெரிகிறது."),
    ("Conclusion", "விளக்கு அணையவில்லை. ஒளியின் திசை மாறியது."),
)


def measure(speakers, speak, listen, *, pickup=False):
    rows = []
    for speaker in speakers:
        for section, line in PROBES:
            job = dict(speaker=speaker, text=line, pickup=pickup,
                       style=delivery_style(section, "facts", line, pickup=pickup))
            audio = speak(job)
            GeminiNarrator._validate(base64.b64decode(audio, validate=True), line)
            cues = json.loads(listen({"audio": audio}))
            if not isinstance(cues, list) or not cues:
                raise ValueError("Missing blind reading")
            heard = " ".join(c["text"] for c in cues)
            rows.append(dict(speaker=speaker, section=section, script=line, heard=heard,
                             match=spoken_tokens(line) == spoken_tokens(heard)))
    return dict(diagnostic_only=True, matched=sum(r["match"] for r in rows), total=len(rows), rows=rows)


if __name__ == "__main__":
    if not studio_ai.active():
        raise SystemExit("Configure local studio first")
    actors = studio_ai.policy()["voices"]
    result = measure([actors["Sulafat"], actors["Charon"]],
                     lambda job: studio_ai.invoke("speech", job),
                     lambda job: studio_ai.invoke("asr", job))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["matched"] != result["total"]:
        raise SystemExit(1)
