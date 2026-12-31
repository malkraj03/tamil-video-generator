"""Admission and accounting for a dedicated unbilled project on the serial Actions worker."""
import fcntl
import hashlib
import json
import os
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import model_routing
import pilot_handoff
from daily_cycle import BUNDLES, enabled_formats, generation_enabled
from daily_state import checkpoint, checkpoint_failure
from quota_limits import CREATIVE, STRUCTURED, VOICE, valid_limits
from release_diagnostics import record
from resilience import Manager, WaitingForProvider


PACIFIC = ZoneInfo("America/Los_Angeles")
FLASH_TIMEOUT_MS = 300_000
# Two extra recognition rounds (full clip + two pause-delimited parts each).
REEL_RECOVERY_LITE = 6
STRUCTURED_TASKS = {"captions", "spoken_captions", "seo", "reference_selection", "metadata", "shot_list"}
# Planning envelopes, not provider limits. Includes one revision and review of the actual MP4.
COSTS = {
    "instagram": {CREATIVE: 7, STRUCTURED: 10, VOICE: 3},
    "shorts": {CREATIVE: 9, STRUCTURED: 12, VOICE: 3},
    "youtube": {CREATIVE: 10, STRUCTURED: 18, VOICE: 10},
}
PAID_SWITCHES = ("ALLOW_PAID_PROVIDERS", "ALLOW_PAID_FALLBACK", "ALLOW_BILLABLE_TTS",
                 "ALLOW_GOOGLE_SEARCH_GROUNDING", "ALLOW_PAID_CLOUD_STORAGE",
                 "ALLOW_PAID_CLOUD_RENDERING", "ALLOW_PAID_GPU")


class BudgetHold(WaitingForProvider):
    pass


def failure_status(exc):
    if isinstance(exc, BudgetHold):
        return "WAITING_FOR_QUOTA"
    if isinstance(exc, WaitingForProvider):
        return "WAITING_FOR_PROVIDER"
    return "REQUIRES_REVIEW"


def staging_preflight():
    """Check the real runner before consuming its single staging admission."""
    import first_season
    from natural_speech import select_narration_profile
    from instagram_story_engine import InstagramStoryEngine, _check_directed_episode
    from visual_engine import require_motion_source

    if (os.getenv("DRY_RUN") != "true" or os.getenv("FREE_TIER_ONLY") != "true"
            or os.getenv("COST_MODE") != "ZERO_BUDGET" or os.getenv("TTS_PROVIDER") != "gemini"
            or os.getenv("GEMINI_TTS_MODEL") != VOICE):
        raise BudgetHold("Expected unbilled dry run with the approved voice model")
    project = os.getenv("GEMINI_PROJECT_ID", "").strip()
    production = os.getenv("PRODUCTION_GEMINI_PROJECT_ID", "").strip()
    if not project or not production or project == production:
        raise BudgetHold("Staging requires a separate project ID")
    observation = snapshot(time.time())
    with ledger() as state:
        for field in ("project_id", "key_sha256"):
            if field in state and state[field] != observation[field]:
                raise BudgetHold("Staging identity changed; reconcile the existing ledger before admission")
        approved = state.get("campaigns", {}).get(os.getenv("GITHUB_SHA"), {}).get("approved", {})
    if "youtube" in enabled_formats():
        require_motion_source()
    pending_formats = set(enabled_formats()) - approved.keys()
    try:
        directions = pilot_handoff.reviewed_directions()
    except ValueError as exc:
        raise BudgetHold(str(exc)) from None
    if directions and "instagram" not in enabled_formats():
        raise BudgetHold("Pilot draft requires Instagram staging")
    held = []
    if "instagram" in pending_formats:
        try:
            state = InstagramStoryEngine().load_state() or {}
            pending = state.get("pending_episode")
            source = first_season.staging_pilot(state) if os.getenv("STAGING_CAMPAIGN") == "true" else None
            if directions and state and source is None:
                raise BudgetHold("Pilot draft requires the unpublished Third Bell pilot")
            if source is not None:
                _check_directed_episode(json.dumps(source), 1)
            elif pending:
                _check_directed_episode(json.dumps(pending), state["next_part_index"] + 1)
                if pending.get("series_id") != state["series_id"]:
                    raise ValueError("Pending Reel belongs to a different series")
            if state.get("casting", {}).get("model", VOICE) != VOICE:
                raise ValueError("Season voice model mismatch")
            select_narration_profile("story", voice_override=os.getenv("INSTAGRAM_GEMINI_TTS_VOICE"))
        except BudgetHold:
            raise
        except (KeyError, ValueError, TypeError, RuntimeError) as exc:
            held.append("instagram")
            print(f"::warning::Instagram preflight failed ({type(exc).__name__}); check handoff and casting")
    if pending_formats - {"instagram"}:
        try:
            select_narration_profile("facts", voice_override=os.getenv("GEMINI_TTS_VOICE"))
        except ValueError:
            held.extend(["shorts", "youtube"])
            print("::warning::Check GEMINI_TTS_VOICE")
    if held:
        if not pending_formats.difference(held):
            raise BudgetHold("No pending format passed preflight; no staging admission spent")
        with open(os.environ["GITHUB_ENV"], "a") as env:
            print("STAGING_HELD_FORMATS=" + ",".join(held), file=env)
    if "instagram" in pending_formats and "instagram" not in held and os.getenv("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            print("probe_reel=true", file=output)
    print("Staging configuration matches the observation; no provider requests made.")


def zero_mode():
    return os.getenv("COST_MODE") == "ZERO_BUDGET" or os.getenv("FREE_TIER_ONLY") == "true"


def day_bounds(now):
    stamp = datetime.fromtimestamp(now, PACIFIC)
    next_day = (stamp + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return stamp.date().isoformat(), next_day.timestamp()


def snapshot(now):
    """An operator observation, never a claim that a peak graph reports live balance."""
    try:
        d = json.loads(os.environ["ZERO_BUDGET_SNAPSHOT"])
        key = os.environ["GEMINI_API_KEY"]
        verified = datetime.fromisoformat(d["verified_at"])
        assert_free = (key and d["key_sha256"] == hashlib.sha256(key.encode()).hexdigest()
                       and valid_limits(d)
                       and verified.tzinfo is not None and verified.timestamp() <= now
                       and day_bounds(verified.timestamp())[0] == day_bounds(now)[0]
                       and d["environment"] == ("staging" if os.getenv("DRY_RUN") == "true" else "production")
                       and all(os.getenv(k, "false") == "false" for k in PAID_SWITCHES))
        if not assert_free:
            raise ValueError
        if os.getenv("GITHUB_ACTIONS") == "true":
            project = os.getenv("GEMINI_PROJECT_ID", "").strip()
            if not project or d.get("project_id") != project:
                raise ValueError
        return d
    except (KeyError, ValueError, TypeError, OverflowError, AttributeError):
        raise BudgetHold("WAITING_FOR_QUOTA: missing, stale or incompatible unbilled project observation") from None


def worker():
    return os.getenv("BUDGET_WORKER_ID") or os.environ.get("DELIVERY_ARTIFACT", "local")


def _path():
    env = "staging" if os.getenv("DRY_RUN") == "true" else "production"
    return model_routing.STATE_DIR / f"budget-{env}.json"


@contextmanager
def ledger():
    path = _path()
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if failure := checkpoint_failure():
            raise BudgetHold(f"{failure}: state checkpoint unconfirmed; restore a fresh worker")
        if path.with_suffix(".unconfirmed").exists():
            raise BudgetHold("Quota checkpoint unconfirmed; restore a confirmed ledger")
        data = json.loads(path.read_text()) if path.exists() else {"version": 1, "jobs": {}, "minute": {}}
        if data.get("version") != 1:
            raise BudgetHold("Unknown budget ledger; no admission")
        before = json.dumps(data, sort_keys=True)
        yield data
        if before != json.dumps(data, sort_keys=True):
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data))
            tmp.replace(path)
            repo = os.getenv("QUOTA_STATE_GIT") or os.getenv("AUTOMATION_STATE_GIT")
            try:
                if os.getenv("GITHUB_ACTIONS") == "true" and zero_mode() and not repo:
                    raise BudgetHold("No durable quota checkpoint configured")
                if repo:
                    checkpoint(path, repo=repo)
            except Exception:
                path.with_suffix(".unconfirmed").touch()
                raise


def _required_routes(dest, restored):
    """Only schedule dependencies still needed; actual calls always check the circuit."""
    if dest == "youtube":
        restored = set()  # Documentary tranches have a separate recovery protocol.
    if "approved_master" in restored:
        return set()
    routes = set()
    if "seo" not in restored:
        routes.update({f"seo/{STRUCTURED}", f"seo_review/{CREATIVE}"})
    if "av_review" not in restored:
        routes.add(f"av_review/{CREATIVE}")
    if "render" not in restored:
        routes.update({f"spoken_captions/{STRUCTURED}", f"speech/{VOICE}"})
        if "editorial" not in restored:
            routes.add(f"text/{CREATIVE}")
            if dest == "instagram":
                if "story_bible" not in restored:
                    routes.add(f"story_outline/{CREATIVE}")
                if "script" not in restored:
                    routes.add(f"story_script/{CREATIVE}")
            elif "research" not in restored:
                routes.add(f"reference_selection/{STRUCTURED}")
    return routes


def _completed_stages(campaign, dest):
    # Admission is a forecast only. stage() still verifies the exact inputs,
    # downloads and file hashes before it can use any checkpoint.
    from campaign import digest
    return {e["stage"] for key, e in campaign["stages"].items()
            if e["format"] == dest and e["status"] == "COMPLETE"
            and e.get("version") == campaign["sha"] and e.get("input_sha256") == key
            and e.get("value") is not None and e.get("sha256") == digest([e["value"], e.get("files")])}


def admit(destinations, *, require_all=False, now=None, cycle=False, preview=False, campaign_id=None):
    if not set(destinations) <= set(enabled_formats()):
        raise BudgetHold("Cannot reserve disabled formats")
    now = time.time() if now is None else now
    d = snapshot(now)
    day, reset = day_bounds(now)
    held = set()
    manager = Manager()
    manager.guard()
    with manager.transaction() as controls:
        for route, provider in controls["providers"].items():
            if (not provider["enabled"] or provider["circuit"] == "BLOCKED" or
                    (provider["circuit"] != "CLOSED" and
                     (not controls["flags"]["automatic_recovery"] or provider["next_attempt"] > now))):
                held.add(route)
    with ledger() as state:
        if state.get("day") != day:
            state.update(day=day, used={}, reset=reset, debits={})
        # Each namespace belongs to one dedicated project. Never silently reuse another balance.
        if state.setdefault("key_sha256", d["key_sha256"]) != d["key_sha256"]:
            raise BudgetHold("Project key changed; reconcile the quota ledger")
        if d.get("project_id") and state.setdefault("project_id", d["project_id"]) != d["project_id"]:
            raise BudgetHold("Project identity changed; reconcile the quota ledger")
        jobs = state["jobs"]
        reservation = None
        if campaign_id:
            campaign = state["campaigns"][os.environ["GITHUB_SHA"]]
            if (campaign["id"] != campaign_id or campaign["worker"] != worker()
                    or campaign["state"] != "PREFLIGHTED" or campaign["lease_until"] <= now):
                raise BudgetHold("Campaign lease lost")
            reservation = campaign["reservation_id"]
        for j in jobs.values():
            if j.get("reserved") and j["lease_until"] <= now:
                j.update(reserved={}, status="WAITING_FOR_QUOTA")
        # Only subtract post-observation charges from a fresh remaining balance.
        # The independent local daily bound still covers all pre-observation debits.
        observed_at = datetime.fromisoformat(d["verified_at"]).timestamp()
        free = {}
        for m in COSTS["youtube"]:
            limits = d["models"][m]
            used = state["used"].get(m, 0)
            charges = state.get("debits", {}).get(m, [])
            before = sum(t < observed_at for t in charges)
            available = min(limits["remaining"] - max(0, used-before), limits["rpd"]-used)
            free[m] = max(0, available - sum(j.get("reserved", {}).get(m, 0) for j in jobs.values()))
        chosen = []
        allocation = {}
        reel_extra = 0
        if cycle:
            for model in free:
                headroom = int(os.getenv("TTS_RECOVERY_HEADROOM" if model == VOICE else "LLM_RECOVERY_HEADROOM", "1"))
                if headroom < 1:
                    raise BudgetHold("Invalid recovery allowance")
                free[model] = max(0, free[model] - headroom)
        state["capacity"] = {dest: min(free[m] // n for m, n in COSTS[dest].items())
                             for dest in enabled_formats()}
        prior = {dest: max((j.get("approved_at", 0) for j in jobs.values() if j["format"] == dest), default=0)
                 for dest in destinations}
        deferred = {}
        for dest in sorted(destinations, key=lambda dest: (prior[dest], list(COSTS).index(dest))):
            restored = _completed_stages(campaign, dest) if reservation else set()
            blocked = _required_routes(dest, restored) & held
            if blocked:
                deferred[dest] = dict(reason="provider_hold", routes=sorted(blocked))
                continue
            envelope = COSTS[dest].copy()
            if reservation:
                # Move the unspent envelope, not a new full allowance per workflow run.
                prior_jobs = [j for j in jobs.values() if j.get("reservation_id") == reservation
                              and j["format"] == dest and j["planned_day"] == day]
                spent = {m: sum(j["used"].get(m, 0) for j in prior_jobs) for m in envelope}
                envelope = {m: max(0, n - spent[m]) for m, n in envelope.items()}
                if "approved_master" in restored:
                    envelope = dict.fromkeys(envelope, 0)
                elif "render" in restored:
                    envelope[VOICE] = 0
                    envelope[CREATIVE] = min(envelope[CREATIVE], 2 if "av_review" in restored else 4)
                    envelope[STRUCTURED] = min(envelope[STRUCTURED], 3)
                elif (dest == "shorts" and os.getenv("ENABLE_OLLAMA_SHORT_LEADS") == "true"
                      and 7 <= free[CREATIVE] < envelope[CREATIVE]):
                    # Local questions save the two discovery calls. Keep a script,
                    # correction, review, revision + review, AV and SEO in budget.
                    envelope[CREATIVE] = free[CREATIVE]
                if cycle and dest == "instagram" and "approved_master" not in restored:
                    limit = COSTS[dest][STRUCTURED] + REEL_RECOVERY_LITE - spent[STRUCTURED]
                    if "render" in restored:
                        limit = min(limit, 3)
                    if limit > 0:
                        envelope[STRUCTURED] = max(1, envelope[STRUCTURED])
                        reel_extra = limit - envelope[STRUCTURED]
                if "approved_master" not in restored and (not envelope[CREATIVE] or not envelope[STRUCTURED]):
                    deferred[dest] = dict(reason="campaign_allowance_exhausted", remaining=envelope)
                    continue
            if cycle and dest == "youtube":
                # A tranche is permission to produce chapters, never to publish a partial film.
                envelope[VOICE] = min(envelope[VOICE], free[VOICE])
            # A caption outage can follow the last reserved pickup. Permit a
            # restore-only worker; charge() still blocks any new synthesis.
            resume_audio = (reservation and dest in ("instagram", "shorts")
                            and restored.intersection({"narration", "pickup"})
                            and campaign["failures"].get(dest, {}).get("stage") in
                            {"speech_validation", "caption_draft", "caption_span", "caption_evidence"}
                            and campaign["failures"][dest]["status"] == "WAITING_FOR_PROVIDER")
            if (envelope[VOICE] or resume_audio or restored.intersection({"render", "approved_master"})) and all(
                    free[m] >= n for m, n in envelope.items()):
                chosen.append(dest)
                allocation[dest] = envelope
                for m, n in envelope.items():
                    free[m] -= n
                if not require_all and not cycle:
                    break
            else:
                deferred[dest] = dict(reason="insufficient_quota", required=envelope, available=free.copy())
        if require_all and len(chosen) != len(destinations):
            chosen = []
        if preview:
            return chosen
        # Allocate only surplus after all base reservations and safety headroom.
        if "instagram" in chosen:
            allocation["instagram"][STRUCTURED] += min(reel_extra, free[STRUCTURED])
        for dest in destinations:
            ident = f"{worker()}:{dest}"
            if ident in jobs:
                raise BudgetHold("Duplicate worker admission")
            jobs[ident] = dict(format=dest, planned_day=day, started=now, required=COSTS[dest],
                               reservation_id=reservation,
                               status="RESERVED" if dest in chosen else "WAITING_FOR_QUOTA",
                               allocated=allocation[dest] if dest in chosen else {},
                               reserved=allocation[dest].copy() if dest in chosen else {}, used={},
                               lease_until=min(reset, now+4*3600), verified_at=d["verified_at"])
        state.update(forecast=chosen, verified_at=d["verified_at"])
        if reservation:
            campaign["deferred"] = deferred
    if reservation:
        for dest, detail in deferred.items():
            print(f"FORMAT_DEFERRED {dest}: {json.dumps(detail, sort_keys=True)}", flush=True)
            record("FORMAT_DEFERRED", destination=dest, **detail)
    return chosen


def can_revise_vertical():
    """Leave one creative call each for final media and SEO review."""
    if os.getenv("STUDIO_MODE") == "local":
        return True
    if not zero_mode():
        return True
    with ledger() as state:
        job = state["jobs"].get(f"{worker()}:{os.getenv('PRODUCTION_FORMAT', '')}", {})
        return job.get("reserved", {}).get(CREATIVE, 0) >= 4


def can_wait_for_probe(model, delay):
    """Do not keep a worker alive for a probe it cannot afford. charge() remains authoritative."""
    ident = f"{worker()}:{os.getenv('PRODUCTION_FORMAT', '')}"
    # Leave room for the minute limiter and one complete Flash request.
    until = time.time() + delay + 60 + FLASH_TIMEOUT_MS / 1000
    with ledger() as state:
        job = state["jobs"].get(ident, {})
        campaign = state.get("campaigns", {}).get(os.getenv("GITHUB_SHA"), {})
        return (campaign.get("worker") == worker() and campaign.get("state") == "RUNNING"
                and campaign.get("lease_until", 0) > until and job.get("lease_until", 0) > until
                and job.get("reserved", {}).get(model, 0) > 0)


def charge(model, tokens=None):
    """Debit before network I/O; failed or ambiguous calls are never refunded."""
    ident = f"{worker()}:{os.getenv('PRODUCTION_FORMAT', '')}"
    if os.getenv("PRODUCTION_FORMAT") not in enabled_formats():
        raise BudgetHold("Disabled production format")
    while True:
        now = time.time()
        d = snapshot(now)
        if model not in COSTS["youtube"]:
            raise BudgetHold("Model has no quality-approved free route")
        m = d["models"][model]
        estimate = m["max_input_tokens"] if tokens is None else tokens
        if not 0 < estimate <= m["max_input_tokens"]:
            raise BudgetHold("Input exceeds verified minute capacity")
        with ledger() as state:
            job = state["jobs"].get(ident, {})
            if job.get("reservation_id"):
                campaign = state["campaigns"][os.environ["GITHUB_SHA"]]
                if (campaign["worker"] != worker() or campaign["state"] != "RUNNING"
                        or campaign["lease_until"] <= now or campaign["reservation_id"] != job["reservation_id"]):
                    raise BudgetHold("Campaign no longer owns reservation")
            remaining = job.get("reserved", {}).get(model, 0)
            reason = ("missing_job" if not job else "identity_mismatch" if state.get("key_sha256") != d["key_sha256"]
                      else "lease_expired" if job.get("lease_until", 0) <= now
                      else "reservation_exhausted" if remaining <= 0 else None)
            if reason:
                record("RESERVATION_HOLD", reason=reason, model=model, reserved=remaining,
                       allocated=job.get("allocated", {}).get(model, 0), worker_used=job.get("used", {}).get(model, 0),
                       day_used=state.get("used", {}).get(model, 0))
                raise BudgetHold("WAITING_FOR_QUOTA: reservation absent, exhausted or expired")
            if (model == VOICE and job.get("reservation_id") and job["format"] in ("instagram", "shorts")
                    and job["reserved"].get(CREATIVE, 0) < 2):
                record("RESERVATION_HOLD", reason="insufficient_final_reviews", model=CREATIVE)
                raise BudgetHold("WAITING_FOR_QUOTA: preserve speech until AV and SEO review fit")
            recent = [[t,n] for t,n in state["minute"].get(model, []) if t > now-60]
            if len(recent) < m["rpm"] and sum(n for _,n in recent)+estimate <= m["tpm"]:
                job["reserved"][model] -= 1
                job["used"][model] = job["used"].get(model, 0)+1
                state["used"][model] = state["used"].get(model, 0)+1
                state.setdefault("debits", {}).setdefault(model, []).append(now)
                state["minute"][model] = recent + [[now, estimate]]
                return
            wait = recent[0][0]+60.1-now
        time.sleep(max(.1, wait))


def finish(dest, status):
    with ledger() as state:
        job = state["jobs"].get(f"{worker()}:{dest}")
        if job and job["status"] == "RESERVED":
            job.update(status=status, reserved={}, finished=time.time())
            if status == "APPROVED":
                job["approved_at"] = job["finished"]


def before_upload(model):
    """Do not upload a private video just to discover that review is ineligible."""
    if not zero_mode():
        return
    observation = snapshot(time.time())
    with ledger() as state:
        job = state["jobs"].get(f"{worker()}:{os.getenv('PRODUCTION_FORMAT', '')}", {})
        if (state.get("key_sha256") != observation["key_sha256"] or job.get("lease_until", 0) <= time.time()
                or job.get("reserved", {}).get(model, 0) <= 0):
            raise BudgetHold("Final review has no active creative reservation")


def action_plan(mode, needed):
    dry = os.getenv("DRY_RUN") == "true"
    enabled = enabled_formats()
    if not enabled:
        raise BudgetHold("All formats disabled")
    if dry and os.getenv("STAGING_CAMPAIGN") == "true":
        from campaign import admit as claim_campaign
        if not generation_enabled():
            raise BudgetHold("Generation or a mandatory quality stage is paused")
        return claim_campaign(enabled, os.getenv("RESUME_STAGING") == "true")
    if not dry and os.getenv("STAGING_CAMPAIGN") == "true":
        from campaign import authorized
        authorized()
        if not set(needed) <= set(enabled):
            raise BudgetHold("Disabled production format")
        return needed  # Only exact approved artifacts, no production generation.
    sha = os.getenv("GITHUB_SHA")
    day = day_bounds(time.time())[0]
    with ledger() as state:
        if not dry:
            # Staging validation markers are separate from production receipts.
            proof = model_routing.STATE_DIR / "staging-validation.json"
            marker = json.loads(proof.read_text()) if proof.exists() else {}
            if not sha or marker.get("sha") != sha or not set(enabled) <= marker.get("artifacts", {}).keys():
                raise BudgetHold("Production blocked until all enabled formats pass staging for this revision")
            if not set(needed) <= set(enabled):
                raise BudgetHold("Reservation includes disabled formats")
        if dry:
            if not sha:
                raise BudgetHold("Staging requires a revision")
            campaign = state.get("campaigns", {}).get(sha, {})
            if campaign.get("day") == day:
                raise BudgetHold("Staging already attempted this Pacific quota day")
            missing = [d for d in enabled if d not in campaign.get("approved", {})]
            if not missing:
                raise BudgetHold("Staging already complete for this revision")
            held = os.getenv("STAGING_HELD_FORMATS", "").split(",")
            missing = [d for d in missing if d not in held]
            if not missing:
                raise BudgetHold("No pending format passed preflight")
            needed = [d for d in missing if d != "youtube"] or ["youtube"]
    if mode == "done":
        return []
    if not needed:
        return []  # Already frozen and reviewed: upload requires no generation reservation.
    if not generation_enabled():
        raise BudgetHold("Generation or a mandatory quality stage is paused")
    snapshot(time.time())
    cycle = bool(os.getenv("PRODUCTION_CYCLE_ID")) and not dry
    selected = admit(needed, require_all=cycle or mode == "resume", cycle=cycle or dry)
    if selected and dry:
        with ledger() as state:
            state.setdefault("campaigns", {}).setdefault(sha, {}).update(day=day, worker=worker(), selected=selected)
    return selected


def documentary_ready():
    """A flag expresses intent; re-enter the calendar only after a staged, viable tranche."""
    if (not generation_enabled() or not zero_mode() or os.getenv("TTS_PROVIDER") != "gemini"
            or os.getenv("GEMINI_TTS_MODEL") != VOICE):
        return False
    try:
        action_plan("resume", [])
        if os.getenv("STAGING_CAMPAIGN") == "true" and os.getenv("DRY_RUN") == "false":
            return True  # Promotion consumes no Gemini calls.
        return bool(admit(["youtube"], cycle=True, preview=True))
    except WaitingForProvider:
        return False


def staging_checkpoint(action):
    if os.environ.get("DRY_RUN") != "true":
        raise RuntimeError("Staging only")
    if action == "validated" and os.getenv("STAGING_CAMPAIGN") == "true":
        from campaign import freeze
        freeze()
        return
    from daily_delivery import BUNDLE, approved_hash, read
    sha = os.environ["GITHUB_SHA"]
    with ledger() as state:
        campaign = state["campaigns"][sha]
        if campaign["worker"] != worker():
            raise BudgetHold("Stale staging worker")
        if action == "stage-work":
            if campaign["selected"] != ["youtube"]:
                raise BudgetHold("Not a staging documentary")
            campaign["work"] = {"run": os.environ["GITHUB_RUN_ID"], "name": os.environ["WORK_NAME"]}
            return
        plan = read(BUNDLE / "plan.json")
        roles = {"instagram": "vertical", "shorts": "short", "youtube": "long"}
        if (set(plan["destinations"]) != set(campaign["selected"]) or
                (plan.get("brand_version"), plan.get("render_review_version"), plan.get("seo_version")) != (2, 1, 1)):
            raise BudgetHold("Staging artifact does not match reserved formats or checks")
        approved = campaign.setdefault("approved", {})
        for dest in campaign["selected"]:
            if roles[dest] in plan:
                if state["jobs"].get(f"{worker()}:{dest}", {}).get("status") != "APPROVED":
                    raise BudgetHold("Missing current worker quality approval")
                approved[dest] = dict(hash=approved_hash(plan, roles[dest]), artifact=worker(),
                                      run=os.environ["GITHUB_RUN_ID"])
        hashes = {roles[d]: item["hash"] for d, item in approved.items()}
        complete = set(enabled_formats()) <= approved.keys() and not plan["errors"]
    if complete:
        path = model_routing.STATE_DIR / "staging-validation.json"
        path.write_text(json.dumps(dict(sha=sha, run=worker(), hashes=hashes, artifacts=approved)))
        checkpoint(path, repo=os.environ["QUOTA_STATE_GIT"])
    message = ("STAGING COMPLETE" if complete else "STAGING INCOMPLETE") + ": approved " + ", ".join(sorted(approved))
    print(message)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as stream:
            print(message, file=stream)
    if plan["errors"]:
        raise RuntimeError("Partial staging: approved outputs preserved; investigate missing formats")


def cli():
    action = sys.argv[1]
    if action in ("validated", "stage-work"):
        staging_checkpoint(action)
        return
    if action == "report":
        if _path().exists():
            state = json.loads(_path().read_text())
            jobs = [j for k,j in state["jobs"].items() if k.startswith(worker()+":")]
            print(json.dumps(dict(worker=worker(), reset=state.get("reset"), jobs=jobs), indent=2))
        return
    if action == "release":
        if checkpoint_failure() or _path().with_suffix(".unconfirmed").exists():
            raise SystemExit("Release blocked: unconfirmed state checkpoint; do not clear reservations locally")
        for dest in COSTS:
            finish(dest, "INTERRUPTED")
        return
    mode = sys.argv[2]
    needed = enabled_formats()
    if mode == "new" and os.getenv("DRY_RUN") != "true":
        journal = model_routing.STATE_DIR / "delivery.json"
        if journal.exists():
            saved = json.loads(journal.read_text())
            if saved.get("cycle"):
                if saved["cycle"]["cycle_id"] != os.getenv("PRODUCTION_CYCLE_ID"):
                    raise BudgetHold("Cannot admit a different production cycle")
                needed = saved["cycle"].get("destinations", BUNDLES[saved["cycle"]["current_slot"]])
            needed = saved.get("preparing", {}).get("destinations", needed)
    if mode == "resume":
        from daily_delivery import BUNDLE, JOURNAL, _role, read
        plan = read(BUNDLE / "plan.json")
        pending = read(JOURNAL)["pending"]
        if not plan.get("render_review_version") or not plan.get("seo_version") or plan.get("brand_version") != 2:
            raise BudgetHold("Legacy pending release requires reconciliation; retaining original receipts")
        needed = [dest for dest in pending["destinations"] if _role(plan, dest) not in plan]
        if os.getenv("STAGING_CAMPAIGN") == "true" and needed:
            raise BudgetHold("Incomplete frozen release; reconcile instead of regenerating approved media")
    try:
        selected = action_plan(mode, needed)
        ready = mode != "done" and (bool(selected) or not needed)
        reason = "reserved" if ready else "WAITING_FOR_QUOTA"
    except BudgetHold as exc:
        ready, selected, reason = False, [], str(exc)
    publish_only = mode == "resume" and not selected and ready
    if mode == "resume" and not ready and any(
            _role(plan, dest) in plan and dest not in pending["receipts"] for dest in pending["destinations"]):
        # Recheck staging authorization independently. A generation hold must not
        # suppress a previously approved upload or invoke an unreserved repair.
        try:
            action_plan(mode, [])
            publish_only = ready = True
        except BudgetHold:
            pass
    notice = ""
    if not ready and mode != "done":
        with ledger() as state:
            incident = [day_bounds(time.time())[0], sorted(needed), reason]
            if incident != state.get("delay"):
                state["delay"] = incident
                notice = f"{reason}; formats={','.join(needed)}; recheck on next eligible run"
    elif ready:
        with ledger() as state:
            state.pop("delay", None)
    print(reason)
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as out:
        print(f"ready={str(ready).lower()}\npublish_only={str(publish_only).lower()}\nformats={','.join(selected)}\nreason={reason}\nnotice={notice}", file=out)
        if os.getenv("DRY_RUN") == "true" and selected == ["youtube"]:
            with ledger() as state:
                work = state["campaigns"][os.environ["GITHUB_SHA"]].get("work", {})
                if work:
                    print(f"work_run={work['run']}\nwork_name={work['name']}", file=out)


if __name__ == "__main__":
    sys.modules["production_budget"] = sys.modules[__name__]
    cli()
