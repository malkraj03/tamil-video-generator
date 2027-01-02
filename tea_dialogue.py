"""Original two-speaker performance fixture. No publishing or production credentials."""
import hashlib
import io
import json
from pathlib import Path

from tiny_voice import REVISION, TinyVoice


ROOT = Path(__file__).resolve().parent
TAKES = ROOT / "temp" / "tea-dialogue"
# Each turn owns the reaction pause after its final syllable, in milliseconds.
LINES = (
    ("male", "லட்சுமி, நீயா?", "Lakshmi, is that you?", 420),
    ("female", "என்னண்ணே, ஊரே என்னைப் பார்த்து ஓடுது.", "Everyone runs when they see me.", 180),
    ("female", "உங்களுக்கு மட்டும் பயமே இல்லையா?", "How come you're not scared?", 400),
    ("male", "பேய் வந்தா என்ன, பால் காரன் வந்தா என்ன?", "Ghost or milkman, what difference does it make?", 150),
    ("male", "டீ போடட்டுமா?", "Want some tea?", 480),
    ("female", "அந்த டீயாலதான் நான் இன்னும் இங்க சுத்திக்கிட்டு இருக்கேன்!", "That tea is why I'm still haunting this place!", 620),
    ("male", "என்னது? என் டீயைக் குடிச்சா இப்படியா ஆகும்?", "Wait! Is this what my tea does to people?", 490),
    ("female", "அட, அதில்லண்ணே!", "Oh, not that!", 240),
    ("female", "கடைசியா இங்க டீ குடிச்சப்ப, ஐம்பது ரூபாய் கொடுத்தேன்.", "Last time I had tea here, I gave you fifty rupees.", 260),
    ("female", "டீ பத்து ரூபாய். மீதி நாற்பது ரூபாய் எங்கே?", "The tea was ten. Where's my forty rupees?", 510),
    ("male", "அடடா, அதுக்கா இத்தனை வருஷம் காத்திருந்தே?", "All these years, you've been waiting for that?", 320),
    ("female", "ஆமா. இப்பவாவது கொடுங்க. என் ஆத்மா சாந்தி அடையட்டும்.", "Yes! Just pay me so my soul can rest in peace.", 720),
    ("male", "லட்சுமி, ஒரு சின்ன பிரச்சனை.", "Lakshmi, there's just one little problem.", 730),
    ("male", "இன்னைக்கும் சில்லறை இல்ல. நாளைக்கு வாம்மா.", "Still no change. Come back tomorrow.", 1050),
    ("female", "நாளைக்கும் இதே நேரம். உங்க வீட்டுல!", "Same time tomorrow. At your house!", 1250),
)


def take_id(index):
    return hashlib.sha256(json.dumps([REVISION, index, LINES[index][:2]]).encode()).hexdigest()


def synthesize():
    voice = TinyVoice(ROOT / "temp" / "short-tiny-voices")
    TAKES.mkdir(exist_ok=True)
    for index, (speaker, line, _, _) in enumerate(LINES):
        clip = voice.synthesize(line, speaker)
        with io.BytesIO() as data:
            clip.export(data, format="wav")
            (TAKES / f"{take_id(index)}.wav").write_bytes(data.getvalue())
        print(index, len(clip), round(clip.dBFS, 1), line, flush=True)


if __name__ == "__main__":
    synthesize()
