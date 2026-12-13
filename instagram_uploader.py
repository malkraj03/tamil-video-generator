"""
Instagram uploader using Meta's resumable Reels upload flow.

This uses the Facebook/Graph API path so the app can upload a local mp4 file
without relying on a public file host, which keeps the automation free-tier
friendly.
"""

import logging
import os
import time
from pathlib import Path
from typing import Optional

import requests

from config import INSTAGRAM_ACCESS_TOKEN, INSTAGRAM_IG_USER_ID, INSTAGRAM_SHARE_TO_FEED

logger = logging.getLogger(__name__)

GRAPH_VERSION = os.getenv("INSTAGRAM_GRAPH_VERSION", "v27.0")
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_VERSION}"


class InstagramRequestError(RuntimeError):
    def __init__(self, step, status, code, subcode):
        self.transient = status == 429 or 500 <= status < 600
        super().__init__(f"Instagram {step}: HTTP {status}, Graph {code}/{subcode}")


class InstagramUploader:
    """Publish Instagram Reels through the Graph API resumable upload flow."""

    def __init__(self, access_token: str = INSTAGRAM_ACCESS_TOKEN,
                 ig_user_id: str = INSTAGRAM_IG_USER_ID):
        self.access_token = access_token
        self.ig_user_id = ig_user_id

    @property
    def enabled(self) -> bool:
        return bool(self.access_token and self.ig_user_id)

    def _check(self, response: requests.Response, step: str) -> dict:
        if response.status_code >= 400:
            # Free-form provider errors may echo the signed staging URL.
            try:
                error = response.json().get("error", {})
                code, subcode = error.get("code"), error.get("error_subcode")
            except (ValueError, AttributeError):
                code, subcode = None, None
            raise InstagramRequestError(step, response.status_code, code, subcode)
        if not response.text.strip():
            return {}
        return response.json()

    def upload_reel(self, video_path: str, caption: str,
                    share_to_feed: bool = INSTAGRAM_SHARE_TO_FEED,
                    poll_timeout_s: int = 420,
                    poll_interval_s: int = 20,
                    video_url: Optional[str] = None, on_container=None,
                    before_publish=None, thumb_offset: Optional[int] = None,
                    _retry_ingestion=True) -> Optional[str]:
        """Upload a local MP4 reel and publish it.

        Returns the published Instagram media ID, or None on failure.
        """
        from resilience import Manager
        Manager().guard("instagram_publishing")
        if not self.enabled:
            logger.warning("Instagram uploader is not configured")
            return None
        if not os.path.exists(video_path):
            logger.error(f"Instagram reel file not found: {video_path}")
            return None

        publishing = False
        step = "container creation"
        try:
            caption = (caption or "")[:2200]
            create_data = {
                "media_type": "REELS", "caption": caption,
                "share_to_feed": "true" if share_to_feed else "false",
                "access_token": self.access_token,
            }
            if video_url:
                if not video_url.startswith("https://"):
                    raise ValueError("Hosted reel URL must use HTTPS")
                create_data["video_url"] = video_url
            else:
                create_data["upload_type"] = "resumable"
            if thumb_offset is not None:
                create_data["thumb_offset"] = int(thumb_offset)
            create_resp = requests.post(
                f"{GRAPH_BASE}/{self.ig_user_id}/media",
                data=create_data,
                timeout=60,
            )
            container = self._check(create_resp, "container creation")
            creation_id = container["id"]
            if on_container:
                on_container(creation_id)
            upload_uri = container.get("uri")
            if not video_url and not upload_uri:
                raise RuntimeError("Instagram upload session missing upload URI")

            if not video_url:
                step = "binary upload"
                file_size = os.path.getsize(video_path)
                with open(video_path, "rb") as f:
                    upload_resp = requests.post(
                        upload_uri,
                        data=f,
                        headers={
                            "Authorization": f"OAuth {self.access_token}",
                            "offset": "0", "file_size": str(file_size),
                            "Content-Type": "application/octet-stream",
                        },
                        timeout=900,
                    )
                self._check(upload_resp, "binary upload")

            step = "processing"
            deadline = time.time() + poll_timeout_s
            status_code = None
            while time.time() < deadline:
                try:
                    status_resp = requests.get(
                        f"{GRAPH_BASE}/{creation_id}",
                        params={"fields": "status_code,status"},
                        headers={"Authorization": f"Bearer {self.access_token}"},
                        timeout=30,
                    )
                except (requests.ConnectionError, requests.Timeout) as exc:
                    logger.warning("Instagram status check interrupted (%s); retrying with TLS verification enabled",
                                   type(exc).__name__)
                    time.sleep(min(poll_interval_s, 5))
                    continue
                status = self._check(status_resp, "status poll")
                status_code = (status.get("status_code") or status.get("status") or "").upper()
                logger.info(f"Instagram reel processing status: {status_code}")
                if status_code == "FINISHED":
                    break
                if status_code in {"ERROR", "EXPIRED"}:
                    raise RuntimeError(f"Instagram container {status_code}")
                time.sleep(poll_interval_s)
            else:
                raise RuntimeError("Timed out waiting for Instagram reel processing")

            publishing = True
            step = "media publication"
            if before_publish:
                before_publish()
            publish_resp = requests.post(
                f"{GRAPH_BASE}/{self.ig_user_id}/media_publish",
                data={
                    "creation_id": creation_id,
                    "access_token": self.access_token,
                },
                timeout=60,
            )
            published = self._check(publish_resp, "publish")
            media_id = published.get("id")
            if media_id:
                logger.info(f"Instagram reel published successfully: {media_id}")
            return media_id

        except Exception as exc:
            reason = str(exc) if isinstance(exc, InstagramRequestError) else type(exc).__name__
            logger.error("Instagram %s failed during %s: %s",
                         "hosted ingestion" if video_url else "resumable delivery", step, reason)
            retryable = (isinstance(exc, InstagramRequestError) and exc.transient
                         or isinstance(exc, (requests.ConnectionError, requests.Timeout))
                         and not isinstance(exc, requests.exceptions.SSLError))
            if not publishing and _retry_ingestion and retryable:
                time.sleep(5)
                return self.upload_reel(video_path, caption, share_to_feed, poll_timeout_s,
                                        poll_interval_s, video_url, on_container, before_publish,
                                        thumb_offset, _retry_ingestion=False)
            if not video_url and step == "binary upload":
                logger.error("If binary ingestion keeps failing, configure private REEL_STAGING_BUCKET "
                             "and its credentials for the hosted-video path")
            return None
