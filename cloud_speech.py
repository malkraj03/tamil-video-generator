"""Opt-in Cloud Text-to-Speech route with the same Tamil Gemini speaker name."""
import base64
import os
from io import BytesIO

import google.auth
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import AuthorizedSession
from pydub import AudioSegment
from pydub.exceptions import CouldntDecodeError
from requests import RequestException


class CloudRouteUnavailable(RuntimeError):
    pass


def _chunks(text):
    # Cloud limits text in UTF-8 bytes, not characters (important for Tamil).
    words = []
    size = 0
    for word in text.split():
        length = len(word.encode())
        if length > 3900:
            raise ValueError("Speech word exceeds Cloud input limit")
        if words and size + length + 1 > 3900:
            yield " ".join(words)
            words, size = [], 0
        words.append(word)
        size += length + 1
    if words:
        yield " ".join(words)


def synthesize_wav(text, style, voice, model):
    try:
        credentials, project = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        headers = {"x-goog-user-project": os.getenv("CLOUD_TTS_PROJECT") or project}
        combined = AudioSegment.empty()
        with AuthorizedSession(credentials) as session:
            for chunk in _chunks(text):
                response = session.post("https://texttospeech.googleapis.com/v1/text:synthesize",
                                        json={"input": {"text": chunk, "prompt": style},
                                              "voice": {"languageCode": "ta-IN", "name": voice, "modelName": model},
                                              "audioConfig": {"audioEncoding": "LINEAR16"}},
                                        headers=headers, timeout=(10, 120))
                if not response.ok:
                    raise CloudRouteUnavailable(f"Cloud speech HTTP {response.status_code}")
                raw = base64.b64decode(response.json()["audioContent"], validate=True)
                if raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
                    raise ValueError("Cloud speech returned no WAV")
                part = AudioSegment.from_file(BytesIO(raw), format="wav")
                if not part.rms:
                    raise ValueError("Cloud speech returned a silent chunk")
                combined += part
    except (GoogleAuthError, RequestException, KeyError, CouldntDecodeError) as exc:
        raise CloudRouteUnavailable(type(exc).__name__) from None
    output = BytesIO()
    combined.export(output, format="wav")
    return output.getvalue()
