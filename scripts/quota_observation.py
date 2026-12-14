"""Build the GitHub variable from verified observations; never print or save the key."""
import argparse
import getpass
import hashlib
import json
import re
from datetime import datetime, timezone


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("environment", choices=("staging", "production"))
    env = parser.parse_args().environment
    if input(f"Dedicated unbilled {env} project, all three models free, paid overages blocked? [yes/no] ") != "yes":
        raise SystemExit("Stop: verify the project before admission.")
    project = getpass.getpass(f"{env.upper()}_GEMINI_PROJECT_ID (project ID only, hidden): ").strip()
    if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project):
        raise SystemExit("Invalid Google project ID. Enter the project ID, not the API key.")
    key = getpass.getpass("Matching Gemini key (hidden, used only to compute its fingerprint): ")
    if not key:
        raise SystemExit("A key fingerprint is required.")
    fingerprint = hashlib.sha256(key.encode()).hexdigest()
    del key
    models = {}
    for name in ("gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.8-flash-tts"):
        print(f"\n{name}: enter verified limits, NOT the 28-day peak.")
        try:
            rpm, rpd, tpm, remaining, bound = map(int, input(
                "RPM limit, RPD limit, TPM limit, remaining this Pacific day, single-input token ceiling (space-separated): ").split())
            if not (min(rpm, rpd, tpm, bound) > 0 and 0 <= remaining <= rpd and bound <= tpm):
                raise ValueError
        except ValueError:
            raise SystemExit("Invalid or unknown limits: do not dispatch.") from None
        models[name] = dict(free=True, rpm=rpm, rpd=rpd, tpm=tpm, remaining=remaining, max_input_tokens=bound)
    print(f"\nCopy the JSON below into {env.upper()}_QUOTA_OBSERVATION (Actions variable):")
    print(json.dumps(dict(environment=env, project_id=project, source="Google AI Studio", billing="unbilled",
        dedicated_project=True, no_paid_overages=True, key_sha256=fingerprint, models=models,
        verified_at=datetime.now(timezone.utc).isoformat())))


if __name__ == "__main__":
    main()
