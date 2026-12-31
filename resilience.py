"""Durable admission control for the single active Actions delivery worker."""
import argparse
import fcntl
import json
import logging
import math
import os
import random
import socket
import time
import uuid
from contextlib import contextmanager
from email.utils import parsedate_to_datetime

import requests

import model_routing
from daily_state import save
from quota_limits import CREATIVE


class WaitingForProvider(RuntimeError):
    pass


class RoutesExhausted(WaitingForProvider):
    def __init__(self, stage, last):
        self.stage = stage
        self.held = last is None
        self.transient = bool(last and last[0] == "transient")
        self.permanent = bool(last and last[0] in ("configuration", "billing", "request"))
        super().__init__(f"{stage}: no eligible successful route; last={last or 'held'}")


class StoreUnavailable(RuntimeError):
    pass


class ContentMiss(ValueError):
    """Healthy endpoint, but no result suitable for this request."""


class RejectedOutput(ValueError):
    """A response arrived but failed an application check. Use fixed, non-sensitive reasons."""


DEFAULTS = dict(threshold=3, cooldown=300, maximum=86400, lease=900, probes=2, attempts=3)
SWITCHES = dict(emergency_shutdown=False, automatic_fallback=True, automatic_recovery=True,
                automatic_publishing=True, youtube_publishing=True, instagram_publishing=True)


def classify(exc, now):
    """Return only safe operational information; never persist exception text or URLs."""
    response = getattr(exc, "response", None)
    code = getattr(response, "status_code", None) or getattr(exc, "status_code", None) or getattr(exc, "code", None)
    try:
        code = int(code)
    except (ValueError, TypeError):
        code = None
    headers = getattr(response, "headers", {}) or {}
    retry = headers.get("Retry-After") or headers.get("retry-after")
    try:
        delay = max(0, int(retry))
    except (ValueError, TypeError):
        try:
            delay = max(0, math.ceil(parsedate_to_datetime(retry).timestamp() - now))
        except (ValueError, TypeError, OverflowError, AttributeError):
            delay = 0
    msg = str(exc).casefold()
    if code == 402 or (code in (403, 429) and any(w in msg for w in (
            "billing disabled", "billing is disabled", "billing_disabled", "billing_not_active",
            "billing must be enabled", "enable billing", "insufficient credits", "payment required"))):
        kind = "billing"
    elif code in (403, 429) and any(w in msg for w in ("daily", "perday", "per_day", "monthly", "quotaexceeded", "quota exhausted")):
        kind = "quota"
    elif code == 429:
        kind = "rate_limit"
    elif code in (401, 403, 404):
        kind = "configuration"
    elif code in (408, 500, 502, 503, 504) or isinstance(exc, (
            TimeoutError, ConnectionError, socket.gaierror, requests.Timeout, requests.ConnectionError
            )) or any(t.__module__.split(".")[0] in ("httpx", "httpx2", "httpcore")
                      and t.__name__ in ("TransportError", "NetworkError", "TimeoutException")
                      for t in type(exc).__mro__):
        kind = "transient"
    else:
        kind = "request"
    return kind, code, delay


class Manager:
    def __init__(self, root=None, clock=time.time, sleep=time.sleep):
        self.staging = os.getenv("STAGING_CAMPAIGN") == "true" and os.getenv("DRY_RUN") == "true"
        self.path = (root or model_routing.STATE_DIR) / ("staging-resilience.json" if self.staging else "resilience.json")
        self.clock, self.sleep = clock, sleep

    @contextmanager
    def transaction(self):
        try:
            with self.path.with_suffix(".lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                state = (json.loads(self.path.read_text()) if self.path.exists() else
                         dict(version=1, flags=dict(SWITCHES), providers={}))
                controls = self.path.with_name("resilience.json")
                if self.staging and controls.exists():
                    live = json.loads(controls.read_text())
                    state["flags"] = live["flags"]
                    for key, policy in live["providers"].items():
                        entry = self.entry(state, key)
                        entry.update(enabled=policy["enabled"] and policy["circuit"] != "BLOCKED",
                                     policy=policy["policy"])
                if state["version"] != 1 or not all(type(state["flags"][k]) is bool for k in SWITCHES):
                    raise ValueError("Invalid control state")
                before = json.dumps(state, sort_keys=True)
                yield state
                if before != json.dumps(state, sort_keys=True):
                    try:
                        save(self.path, state)
                        if self.staging:
                            from daily_state import checkpoint
                            checkpoint(self.path, repo=os.getenv("QUOTA_STATE_GIT"))
                    except Exception:
                        # The local rename may have succeeded while the remote
                        # checkpoint failed. Don't admit work from that copy.
                        self.path.with_suffix(".unconfirmed").touch()
                        raise
        except (WaitingForProvider, StoreUnavailable):
            raise
        except Exception as exc:
            raise StoreUnavailable(f"Cannot use resilience state ({type(exc).__name__}); no further requests") from None

    def guard(self, feature=None):
        with self.transaction() as data:
            flags = data["flags"]
            if self.path.with_suffix(".unconfirmed").exists():
                raise StoreUnavailable("State checkpoint not confirmed; restore before continuing")
            if (flags["emergency_shutdown"] or (feature and not flags[feature])
                    or (feature in ("youtube_publishing", "instagram_publishing") and not flags["automatic_publishing"])):
                raise WaitingForProvider(f"Operator hold: {feature or 'generation'}")

    @staticmethod
    def entry(state, key):
        return state["providers"].setdefault(key, dict(enabled=True, circuit="CLOSED", generation=0,
            failure_count=0, consecutive_failures=0, recovered=0, trips=0, next_attempt=0, history=[], policy={}))

    def overload_until(self, key):
        """Read a transient hold without claiming the exclusive recovery probe."""
        with self.transaction() as state:
            route = state["providers"].get(key, {})
            flags = state["flags"]
            if (flags["automatic_recovery"] and not flags["emergency_shutdown"]
                    and route.get("enabled") and route.get("circuit") == "OPEN"
                    and route.get("reason") == "transient"):
                return route["next_attempt"]
        return 0

    def admit(self, key, primary):
        now = self.clock()
        with self.transaction() as state:
            if self.path.with_suffix(".unconfirmed").exists():
                raise StoreUnavailable("State checkpoint not confirmed; restore before continuing")
            flags = state["flags"]
            if flags["emergency_shutdown"]:
                raise WaitingForProvider("Emergency shutdown")
            if not primary and not flags["automatic_fallback"]:
                return None
            p = self.entry(state, key)
            p["primary"] = primary
            if not p["enabled"] or p["circuit"] == "BLOCKED":
                return None
            policy = DEFAULTS | p["policy"]
            if p["circuit"] != "CLOSED":
                if not flags["automatic_recovery"] or now < p["next_attempt"]:
                    return None
                p.update(circuit="HALF_OPEN", token=uuid.uuid4().hex, next_attempt=now + policy["lease"])
                return p["generation"], p["token"], 1
            return p["generation"], None, policy["attempts"]

    def finish(self, key, ticket, failure=None, *, defer_overload=False):
        now = self.clock()
        with self.transaction() as state:
            p = state["providers"][key]
            generation, token, _ = ticket
            if generation != p["generation"] or token != p.get("token"):
                return False  # stale result cannot close a newer circuit
            policy = DEFAULTS | p["policy"]
            if failure is None:
                # Do not push a Git snapshot per healthy stock search or TTS
                # chapter. Exact health transitions are still synchronous.
                if token or p["consecutive_failures"] or now - p.get("last_success", -300) >= 300:
                    p.update(last_success=now, consecutive_failures=0)
                if token:
                    p["recovered"] += 1
                    p.update(token=None, next_attempt=now)
                    if p["recovered"] >= policy["probes"]:
                        p.update(circuit="CLOSED", trips=0, generation=generation+1)
                    p["history"] = (p["history"] + [[now, "probe_ok", p["circuit"]]])[-32:]
                return False
            kind, code, retry_after = failure
            p.update(last_failure=now, reason=kind, status_code=code, failure_count=p["failure_count"]+1)
            if kind == "request" and not token:
                return False  # invalid input or quality failure is not a provider outage
            p["consecutive_failures"] += 1
            if kind in ("billing", "configuration"):
                p.update(circuit="BLOCKED", next_attempt=0)
            elif (token or retry_after or kind in ("rate_limit", "quota") or defer_overload
                  or p["consecutive_failures"] >= policy["threshold"]):
                cooldown = min(policy["maximum"], policy["cooldown"] * 2**min(20, p["trips"]))
                # Shared staging health survives campaign revisions. Keep default
                # overload backoff inside the sibling's ten-minute probe window.
                if (self.staging and key.endswith(f"/{CREATIVE}") and kind == "transient"
                        and not {"cooldown", "maximum"}.intersection(p["policy"])):
                    cooldown = min(cooldown, 480)
                wait = max(retry_after, 86400 if kind == "quota" else 0,
                           min(policy["maximum"], cooldown + random.uniform(0, cooldown * .2)))
                p.update(circuit="OPEN", next_attempt=now+wait, trips=p["trips"]+1)
            else:
                return kind == "transient"
            p.update(token=None, generation=generation+1, recovered=0)
            p["history"] = (p["history"] + [[now, kind, p["circuit"]]])[-32:]
            return False

    def _gemini_overload_delay(self, key, ticket, attempt, retry):
        if retry:
            # Full jitter near zero can spend both editorial calls in one outage.
            floor = min(240, 60 * 2**(attempt-1))
            return random.uniform(floor, floor * 1.5)
        # Retry-After or the failure threshold opened the circuit. Wait only
        # for our own transition; admit() still owns the exclusive probe.
        with self.transaction() as state:
            p = state["providers"][key]
            if (state["flags"]["automatic_recovery"] and p["enabled"]
                    and p["circuit"] == "OPEN" and p["generation"] == ticket[0]+1
                    and attempt < (DEFAULTS | p["policy"])["attempts"]
                    and p["reason"] == "transient"):
                delay = max(0, p["next_attempt"] - self.clock())
                if delay <= 600:
                    return delay
        return None

    def fallback_ready(self, key):
        with self.transaction() as state:
            p = state["providers"].get(key, {})
            return (state["flags"]["automatic_fallback"] and p.get("enabled", True)
                    and (p.get("circuit", "CLOSED") == "CLOSED" or
                         (p["circuit"] in ("OPEN", "HALF_OPEN") and state["flags"]["automatic_recovery"]
                          and p["next_attempt"] <= self.clock())))

    def run(self, stage, routes, primary, operation, attempts=3, base_delay=1, prefer=None, health=None,
            probe_budget=None, transient_only=False):
        last, failures = None, []
        with self.transaction() as state:
            p = state["providers"].get(f"{stage}/{primary}", {})
            if (p.get("circuit") in ("OPEN", "HALF_OPEN") and self.clock() >= p["next_attempt"]
                    and primary in routes):
                routes = [primary, *(r for r in routes if r != primary)]
        for route in routes:
            if transient_only and route != primary:
                # A veto, operator block or bad request must never seek a second opinion.
                if not (last and last[0] == "transient" or
                        not last and self.overload_until(f"{stage}/{primary}") > self.clock()):
                    break
            key = f"{stage}/{route}"
            for attempt in range(1, min(5, max(1, attempts))+1):
                ticket = self.admit(key, route == primary)
                if ticket is None:
                    break
                started = time.monotonic()
                try:
                    if ticket[1] and health:
                        health(route)
                    result = operation(route)
                except (StoreUnavailable, WaitingForProvider):
                    raise
                except ContentMiss:
                    self.finish(key, ticket)
                    break
                except Exception as exc:
                    if isinstance(exc, MemoryError) or isinstance(exc, OSError) and exc.errno in (12, 13, 28, 30):
                        raise  # local resource exhaustion, not a provider outage
                    failure = classify(exc, self.clock())
                    if failure[0] in ("rate_limit", "quota", "billing") and os.getenv("COST_MODE") == "ZERO_BUDGET":
                        from production_budget import BudgetHold
                        self.finish(key, ticket, failure)
                        if failure[0] == "billing":
                            raise RoutesExhausted(stage, failure) from None
                        raise BudgetHold(f"WAITING_FOR_QUOTA: {stage}/{route} {failure[0]}") from None
                    last = failure
                    failures.append(exc)
                    # Don't send the sibling format straight into the same Flash outage.
                    flash_outage = self.staging and route == CREATIVE and failure[0] == "transient"
                    defer = flash_outage and attempt >= min(ticket[2], attempts, 5)
                    retry = self.finish(key, ticket, failure, defer_overload=defer)
                    logging.warning("provider_failure job=%s stage=%s route=%s attempt=%d kind=%s code=%s elapsed=%.2f",
                                    os.getenv("GITHUB_RUN_ID", "local"), stage, route, attempt, *failure[:2], time.monotonic()-started)
                    if isinstance(exc, RejectedOutput):
                        logging.warning("Rejected %s response: %s", stage, exc)
                        if os.getenv("COST_MODE") == "ZERO_BUDGET":
                            raise
                    # A failed half-open probe consumed one ticket, not necessarily
                    # the whole request budget. Re-enter via admit after cooldown.
                    # A 503 on an exclusive recovery probe confirms the outage.
                    # Save the next debit for a later worker, not another transport.
                    reprobe = (flash_outage and probe_budget and ticket[1] and attempt == 1
                               and attempts >= 2 and failure[1] != 503)
                    if not reprobe and attempt >= min(ticket[2], attempts, 5):
                        break
                    if failure[0] == "transient" and route.startswith("gemini-"):
                        delay = self._gemini_overload_delay(key, ticket, attempt, retry)
                        if delay is None or (flash_outage and probe_budget and not probe_budget(route, delay)):
                            break
                        logging.warning("Gemini transient: rechecking %s in %.1fs before attempt %d",
                                        key, delay, attempt+1)
                        self.sleep(delay)
                    elif retry:
                        self.sleep(random.uniform(0, min(60, base_delay * 2**(attempt-1))))
                    else:
                        break
                else:
                    self.finish(key, ticket)
                    if prefer:
                        prefer(route)
                    return result
        for failure in reversed(failures):
            if isinstance(failure, RejectedOutput):
                raise failure from None
        if failures and all(isinstance(e, (KeyError, ValueError, TypeError)) for e in failures):
            raise ValueError(f"{stage}: no provider produced valid output") from None
        raise RoutesExhausted(stage, last)


def main():
    parser = argparse.ArgumentParser(description="Inspect or change the restored resilience state")
    parser.add_argument("action", choices=("status", "enable", "disable", "reset", "policy"))
    parser.add_argument("key", nargs="?")
    parser.add_argument("values", nargs="*", help="Policy name=positive_integer")
    args = parser.parse_args()
    mgr = Manager()
    with mgr.transaction() as state:
        if args.action == "status":
            print(json.dumps(state, indent=2))
        elif args.key in SWITCHES and args.action in ("enable", "disable"):
            state["flags"][args.key] = args.action == "enable"
        elif args.key and "/" in args.key:
            p = mgr.entry(state, args.key)
            if args.action == "policy":
                for pair in args.values:
                    key, value = pair.split("=", 1)
                    if key not in DEFAULTS or not 1 <= int(value) <= 2592000:
                        parser.error("Invalid provider policy")
                    p["policy"][key] = int(value)
            elif args.action == "reset":
                p.update(circuit="OPEN", next_attempt=0, generation=p["generation"]+1, token=None, recovered=0)
            else:
                p["enabled"] = args.action == "enable"
        else:
            parser.error("Expected a global flag or stage/provider")


if __name__ == "__main__":
    main()
