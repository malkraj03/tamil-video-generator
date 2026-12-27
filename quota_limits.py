"""Shared observation checks for admission and the credential-free scheduler."""

CREATIVE = "gemini-3.8-flash"
STRUCTURED = "gemini-3.5-flash-lite"
VOICE = "gemini-3.8-flash-tts"


def valid_limits(observation):
    try:
        if (observation["billing"] != "unbilled" or observation["dedicated_project"] is not True
                or observation["no_paid_overages"] is not True or observation["source"] != "Google AI Studio"):
            return False
        for model in (CREATIVE, STRUCTURED, VOICE):
            m = observation["models"][model]
            if (m["free"] is not True or not all(type(m[k]) is int and m[k] > 0 for k in
                    ("rpm", "rpd", "tpm", "max_input_tokens")) or m["max_input_tokens"] > m["tpm"]
                    or type(m["remaining"]) is not int or not 0 <= m["remaining"] <= m["rpd"]):
                return False
    except (KeyError, TypeError):
        return False
    return True
