"""Read-only destination verification. Never log provider response bodies or tokens."""
import json
import os

import requests
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from instagram_uploader import GRAPH_BASE


def youtube():
    creds = Credentials(token=None, client_id=os.environ["YOUTUBE_CLIENT_ID"],
                        client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
                        refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
                        token_uri="https://oauth2.googleapis.com/token")
    try:
        creds.refresh(Request())
    except RefreshError as exc:
        return "invalid_grant" if "invalid_grant" in str(exc) else "refresh_failed"
    response = requests.get("https://www.googleapis.com/youtube/v3/channels",
                            params={"mine": "true", "part": "id", "fields": "items(id),nextPageToken"},
                            headers={"Authorization": "Bearer " + creds.token}, timeout=20,
                            allow_redirects=False)
    if response.status_code != 200:
        return f"read_failed_{response.status_code}"
    result = response.json()
    channels = result.get("items", [])
    if len(channels) != 1 or result.get("nextPageToken"):
        return "ambiguous_channel"
    expected = os.getenv("YOUTUBE_CHANNEL_ID")
    if not expected:
        return "channel_id_not_configured"
    return "verified" if channels[0].get("id") == expected else "channel_mismatch"


def instagram():
    expected = os.environ["INSTAGRAM_IG_USER_ID"]
    if not expected.isascii() or not expected.isdecimal():
        return "invalid_account_id"
    response = requests.get(f"{GRAPH_BASE}/{expected}", params={"fields": "id,username"},
                            headers={"Authorization": "Bearer " + os.environ["INSTAGRAM_ACCESS_TOKEN"]},
                            timeout=20, allow_redirects=False)
    result = response.json()
    if response.status_code != 200 or "error" in result:
        err = result.get("error", {})
        codes = [str(err[k]) for k in ("code", "error_subcode") if type(err.get(k)) is int]
        return "_".join(["read_failed", str(response.status_code), *codes])
    return "verified" if result.get("id") == expected and result.get("username") else "account_mismatch"


def check(destinations):
    results = {}
    for name, probe, roles in (("youtube", youtube, {"shorts", "youtube"}),
                               ("instagram", instagram, {"instagram"})):
        if roles.intersection(destinations):
            try:
                results[name] = probe()
            except KeyError:
                results[name] = "missing_configuration"
            except Exception:
                results[name] = "read_unavailable"
    return results


if __name__ == "__main__":
    status = check(["youtube", "instagram"])
    print(json.dumps(status))
    raise SystemExit(int(any(v != "verified" for v in status.values())))
