"""Resolve an unarchived Actions MP4 to a short-lived URL for Meta ingestion."""
import argparse
import os
import time
from pathlib import Path
from urllib.parse import urlsplit

import requests


def resolve(env, path):
    artifact_id = env["REEL_ARTIFACT_ID"]
    if not artifact_id.isdecimal():
        raise ValueError("Expected a numeric artifact ID")
    endpoint = (f"https://api.github.com/repos/{env['GITHUB_REPOSITORY']}"
                f"/actions/artifacts/{artifact_id}/zip")
    # Only GitHub gets the runner token. Meta must be able to GET the raw
    # bytes anonymously, so probe the redirect in a separate request.
    redirect = requests.get(endpoint, headers={"Authorization": f"Bearer {env['GH_TOKEN']}"},
                            allow_redirects=False, timeout=20)
    url = redirect.headers.get("Location", "")
    if redirect.status_code != 302 or urlsplit(url).scheme != "https" or not url.isascii() or any(c.isspace() for c in url):
        raise ValueError("No signed HTTPS artifact redirect")
    with path.open("rb") as source:
        prefix = source.read(32)
    with requests.get(url, headers={"Range": "bytes=0-31"}, stream=True, timeout=20) as probe:
        if (probe.status_code not in (200, 206) or prefix[4:8] != b"ftyp"
                or next(probe.iter_content(32), b"") != prefix):
            raise ValueError("Hosted response is not the expected raw MP4")
    return url


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--probe", type=Path)
    args = parser.parse_args()
    for delay in (0, 3, 8):
        time.sleep(delay)
        try:
            url = resolve(os.environ, args.probe or Path(os.getenv("REEL_LOCAL_PATH", "temp/delivery/vertical.mp4")))
            break
        except (requests.RequestException, OSError, ValueError) as exc:
            # Requests exception strings can include the signed URL.
            if delay == 8:
                raise SystemExit(f"Cannot stage Reel over HTTPS ({type(exc).__name__})") from None
    if args.probe:
        print("Synthetic MP4 prefix verified. No Meta request made.")
        raise SystemExit(0)
    print("::add-mask::" + url.replace("%", "%25"))
    with open(os.environ["GITHUB_ENV"], "a") as output:
        print("IG_ARTIFACT_VIDEO_URL=" + url, file=output)
