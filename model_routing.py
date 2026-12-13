"""Prefer a working fallback for a fixed window, without disabling other routes."""
import json
import logging
import os
import time

from config import STATE_DIR
from daily_state import save


class RouteWindow:
    def __init__(self, kind, candidates):
        self.routes = list(dict.fromkeys(c for c in candidates if c))
        self.primary = self.routes[0]
        self.path = STATE_DIR / f"{kind}_route.json"
        try:
            flag = "MODEL_FALLBACK_DAYS" if kind in ("text", "speech") else "PIPELINE_FALLBACK_DAYS"
            self.days = int(os.getenv(flag, "0"))
            if not 0 <= self.days <= 7:
                raise ValueError
        except ValueError:
            logging.warning("%s must be 0-7; using ordinary failover", flag)
            self.days = 0
        if self.days and self.path.is_file():
            try:
                state = json.loads(self.path.read_text())
                preferred = state["route"]
                if (state["primary"] == self.primary and state["until"] > time.time()
                        and preferred in self.routes):
                    self.routes.remove(preferred)
                    self.routes.insert(0, preferred)
            except (KeyError, TypeError, ValueError, OSError):
                logging.warning("Ignoring invalid %s route preference", kind)

    def success(self, route):
        # No sliding expiry: healthy requests on the preferred model must not
        # postpone the next primary probe. No credentials or transcripts here.
        if not self.days or route == self.routes[0]:
            return
        until = int(time.time() + self.days * 86400) if route != self.primary else 0
        try:
            save(self.path, {"route": route, "primary": self.primary, "until": until})
        except Exception as exc:
            logging.warning("Could not persist optional model preference (%s)", type(exc).__name__)
        logging.info("%s preference: %s until %s UTC", self.path.stem, route,
                     time.strftime("%Y-%m-%d %H:%M", time.gmtime(until)) if until else "primary restored")
