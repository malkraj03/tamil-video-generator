"""Conservative equivalences for spoken Tamil. Similarity is diagnostic only."""
import re
import subprocess
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache

import numpy as np

from release_diagnostics import safe_text


NUMBERS = dict(zip(
    "பூஜ்ஜியம் ஒன்று இரண்டு மூன்று நான்கு ஐந்து ஆறு ஏழு எட்டு ஒன்பது பத்து பதினொன்று பன்னிரண்டு பதின்மூன்று பதினான்கு பதினைந்து பதினாறு பதினேழு பதினெட்டு பத்தொன்பது இருபது".split(),
    map(str, range(21))))
NUMBERS.update({"நூறு": "100", "ஆயிரம்": "1000"})
PRONUNCIATIONS = {"தஞ்சாவூர்": "thanjavur", "பிரகதீஸ்வரர்": "brihadisvara"}


def tokens(text):
    text = unicodedata.normalize("NFC", text.casefold()).replace("−", "-")
    text = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text)
    text = re.sub(r"\ba(?:\.\s*|\s+)i\b", "ai", text)
    text = re.sub(r"(?<!\d)-(?!\s*\d)", " ", text)
    text = re.sub(r"(?<!\d)[.,]|[.,](?!\d)", " ", text)
    words = "".join(c if unicodedata.category(c)[0] in "LMN" or c in "+-.,%/₹$" else " "
                    for c in text).split()
    result = []
    for word in words:
        if result and result[-1] == "இருபத்து" and NUMBERS.get(word) in tuple("123456789"):
            result[-1] = "2" + NUMBERS[word]
        else:
            result.append(PRONUNCIATIONS.get(word, NUMBERS.get(word, word)))
    return result


# Fiction only. Never strip Tamil suffixes or fold similar letters globally.
STORY_FORMS = {
    "பால்கனி": "balcony", "ஃபியூஸ்": "fuse", "இன்டர்வல்": "interval", "இன்டர்வெல்": "interval",
    "அடிச்சுது": "அடிச்சது", "சொல்லாம": "சொல்லாமல்", "தடவ": "தடவை",
    "ஃபியூஸை": "fuse ஐ", "ஃபியூஸைக்": "fuse ஐக்", "பேர்தானே": "பேர் தானே",
    "பேருதானே": "பேர் தானே", "மட்டும்தானே": "மட்டும் தானே",
    "கேட்டுது": "கேட்டது", "அம்மாவுடைய": "அம்மாவின்", "கழட்டிய": "கழற்றிய",
    "மணிசத்தம்": "மணி சத்தம்", "பால்கனியில": "பால்கனியில்",
    "கயிற்றை": "கயிறை", "தேனீரில்": "தேநீரில்", "தேநீர்ல": "தேநீரில்",
    "தரையில": "தரையில்", "பார்க்கவில்ல": "பார்க்கவில்லை",
    "ரவிமாமா": "ரவி மாமா",
}
LINKED_FORMS = {"மணியைப்": "ப", "நாற்காலியைத்": "த", "கடிகாரத்தைக்": "க",
                "கடிகாரத்தைப்": "ப", "திரும்பிப்": "ப", "பருத்திக்": "க",
                "கம்பிக்குக்": "க", "கண்களைப்": "ப"}


def spoken_tokens(text, story=False):
    words = tokens(text)
    if not story:
        return words
    result = []
    for i, word in enumerate(words):
        following = words[i+1] if i+1 < len(words) else ""
        if word in LINKED_FORMS and following.startswith(LINKED_FORMS[word]):
            word = word[:-2]
        if word == "பேரு" and following == "தானே":
            word = "பேர்"
        if word == "வேற" and following == "யாராவது":
            word = "வேறு"
        if word == "உள்ள" and following == "இருக்கிறார்களா" and i and words[i-1] == "யாராவது":
            word = "உள்ளே"
        if word == "மேல" and following in {"பார்க்கவில்லை", "பார்க்கவில்ல"}:
            word = "மேலே"
        if word == "இல்லாம" and i and words[i-1] == "மின்சாரம்":
            word = "இல்லாமல்"
        if word == "ஆனா" and following in {"கயிறை", "கயிற்றை"}:
            word = "ஆனால்"
        if word == "கீழ" and following == "சென்றது":
            word = "கீழே"
        if word == "முறையா" and i and words[i-1] == "முதல்":
            word = "முறையாக"
        if word == "தனியா" and i and words[i-1] == "மட்டும்" and following == "இருந்தது":
            word = "தனியாக"
        if word == "இல்ல" and i and words[i-1] in {"மின்சாரம்", "பதில்", "பார்க்கவே"}:
            word = "இல்லை"
        result.extend(STORY_FORMS.get(word, word).split())
    return result


def comparison(expected, heard, *, story=False):
    left, right = spoken_tokens(expected, story), spoken_tokens(heard, story)
    matcher = SequenceMatcher(None, left, right, autojunk=False)
    missing, added, repeated, substitutions = [], [], [], []
    for change, a, b, c, d in matcher.get_opcodes():
        if change != "equal":
            missing.extend(left[a:b])
            added.extend(right[c:d])
            if change == "replace":
                substitutions.append((left[a:b], right[c:d]))
            for size in range(min(8, d-c), 0, -1):
                if right[c:c+size] in (right[max(0, c-size):c], right[c+size:c+2*size]):
                    repeated.extend(right[c:c+size])
                    break
    def scripts(s):
        return dict(tamil=len(re.findall(r"[\u0b80-\u0bff]+", s)), latin=len(re.findall(r"[A-Za-z]+", s)))
    if "[redacted]" in (safe_text(expected), safe_text(heard)):
        return dict(similarity=round(matcher.ratio(), 4), redacted=True)

    def excerpt(words):
        return safe_text(" ".join(words[:12]))
    return dict(similarity=round(matcher.ratio(), 4), missing=excerpt(missing), additional=excerpt(added),
                possible_name_or_term_changes=[(excerpt(a), excerpt(b)) for a, b in substitutions[:4]],
                english_changes=excerpt([w for w in missing + added if re.search("[a-z]", w)]),
                repeated=excerpt(repeated), expected_scripts=scripts(expected), heard_scripts=scripts(heard),
                expected_numbers=re.findall(r"[-+]?\d+(?:[.,]\d+)*", " ".join(left))[:12],
                heard_numbers=re.findall(r"[-+]?\d+(?:[.,]\d+)*", " ".join(right))[:12])


@lru_cache(maxsize=1)
def _local_model(directory):
    from faster_whisper import WhisperModel
    return WhisperModel(directory, device="cpu", compute_type="int8", cpu_threads=2, local_files_only=True)


def independent_transcript(directory, path):
    pcm = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path),
                                   "-ac", "1", "-ar", "16000", "-f", "f32le", "-"], timeout=120)
    segments, _ = _local_model(directory).transcribe(np.frombuffer(pcm, dtype="<f4"), language="ta",
                                                    beam_size=3, condition_on_previous_text=False)
    return " ".join(s.text for s in segments)
