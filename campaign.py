"""Durable staging campaign. The budget ledger is the only mutable commit point."""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from cryptography.fernet import InvalidToken

import model_routing
import production_budget as budget
from daily_cycle import IST, enabled_formats
from daily_state import _cipher, checkpoint, checkpoint_failure
from resilience import Manager, RejectedOutput, WaitingForProvider


WINDOW = 7 * 86400
MAX_WORKERS = 8
LEASE = 4 * 3600
ROLES = {"instagram": "vertical", "shorts": "short", "youtube": "long"}
WAIT = {"WAITING_FOR_PROVIDER", "WAITING_FOR_QUOTA", "PARTIALLY_COMPLETED"}
STOP = {"FAILED_PERMANENT", "REQUIRES_OPERATOR_ACTION"}
TRANSITIONS = {
    "CREATED": {"PREFLIGHTED"},
    "PREFLIGHTED": {"QUOTA_ADMITTED", "WAITING_FOR_QUOTA", "WAITING_FOR_PROVIDER"},
    "QUOTA_ADMITTED": {"RUNNING"},
    "RUNNING": WAIT | {"READY_FOR_REVIEW"},
    **{s: {"PREFLIGHTED"} for s in WAIT},
    "READY_FOR_REVIEW": {"STAGING_COMPLETE", "WAITING_FOR_PROVIDER"},
    "STAGING_COMPLETE": {"PRODUCTION_AUTHORIZED"},
    "PRODUCTION_AUTHORIZED": {"PUBLISHING"},
    "PUBLISHING": {"PUBLISHED"},
}


def move(c, state):
    old = c["state"]
    if state != old and (old not in TRANSITIONS or state not in TRANSITIONS[old] | STOP):
        raise ValueError(f"Invalid campaign transition {old} -> {state}")
    c.update(state=state, updated=time.time())


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def file_hash(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def active():
    return os.getenv("STAGING_CAMPAIGN") == "true" and os.getenv("DRY_RUN") == "true"


def current(state, *, owner=True):
    c = state["campaigns"][os.environ["GITHUB_SHA"]]
    if owner and (c["worker"] != budget.worker() or c["lease_until"] <= time.time()):
        raise budget.BudgetHold("Stale campaign worker")
    return c


def rejected_take(inputs, *, reject=False, pickup=False, repair=()):
    """A rejected WAV must not be replayed from a prior worker's artifact."""
    if not active() or not inputs:
        return False
    def key(stage):
        return digest([os.environ["GITHUB_SHA"], os.environ["PRODUCTION_FORMAT"], stage, inputs])
    with budget.ledger() as state:
        stages = current(state)["stages"]
        if reject:
            entry = stages[key("pickup" if pickup else "narration")]
            entry["status"] = "REJECTED"
            if not pickup and repair and entry.get("files") == [repair[3]]:
                entry["repair"] = repair
        elif stages.get(key("pickup"), {}).get("status") == "REJECTED":
            raise RejectedOutput("Narration and its pronunciation pickup were both rejected")
        return stages.get(key("narration"), {}).get("status") == "REJECTED"


def restore_splice_source(inputs, path):
    """Restore an interrupted retake's working copy, never a playable checkpoint."""
    key = digest([os.environ["GITHUB_SHA"], os.environ["PRODUCTION_FORMAT"], "narration", inputs])
    with budget.ledger() as state:
        entry = current(state)["stages"].get(key, {})
    plan = entry.get("repair")
    if (entry.get("status") != "REJECTED" or not plan or entry.get("files") != [plan[3]]
            or entry.get("sha256") != digest([entry["value"], entry["files"]])):
        return ()
    return tuple(plan) if _restore_files(entry, [path]) else ()


def expired(c, now):
    return now >= c["created"] + WINDOW or c["attempts"] >= MAX_WORKERS


def _identity(formats, observation):
    inputs = [os.environ["GITHUB_SHA"], "staging", sorted(formats), observation["project_id"],
              observation["key_sha256"], bool(os.getenv("TAMIL_ASR_MODEL_DIR")),
              os.getenv("GEMINI_TTS_VOICE", "auto"), os.getenv("INSTAGRAM_GEMINI_TTS_VOICE", "auto")]
    if pin := os.getenv("REVIEWED_PILOT_SHA256"):
        inputs.append(pin)
    if comparison := os.getenv("REVIEWED_EDITORIAL_BENCHMARK"):
        inputs.append(["editorial-review", digest(comparison)])
    if "shorts" in formats and os.getenv("ENABLE_OLLAMA_SHORT_LEADS") == "true":
        inputs.append("ollama-short-leads-v1")
    return digest(inputs)


def claim(state, formats, observation, resume, now):
    sha = os.environ["GITHUB_SHA"]
    identity = _identity(formats, observation)
    campaigns = state.setdefault("campaigns", {})
    c = campaigns.get(sha)
    if not c:
        if resume:
            raise budget.BudgetHold("No matching staging campaign")
        c = campaigns[sha] = dict(id=identity, sha=sha, state="CREATED", created=now,
            formats=sorted(formats), reservation_id=uuid.uuid4().hex, approved={}, attempts=0,
            stages={}, failures={}, next_retry_at=0, release_day=datetime.fromtimestamp(
                now, IST).date().isoformat())
    elif c["state"] in STOP | {"STAGING_COMPLETE"} or expired(c, now):
        raise budget.BudgetHold("Campaign closed or recovery limit reached")
    elif not resume or c.get("id") != identity:
        raise budget.BudgetHold("Existing campaign: resume with original revision, project and formats")
    elif max(c["lease_until"], c["next_retry_at"]) > now:
        raise budget.BudgetHold("Campaign leased or retry not yet eligible")
    else:
        if c["state"] in ("RUNNING", "READY_FOR_REVIEW"):
            move(c, "WAITING_FOR_PROVIDER")
        for job in state["jobs"].values():
            if job.get("reservation_id") == c["reservation_id"]:
                job["reserved"] = {}
                if job["status"] == "RESERVED":
                    job.update(status="INTERRUPTED", finished=now)
    move(c, "PREFLIGHTED")
    c.update(worker=budget.worker(), run_id=os.environ["GITHUB_RUN_ID"], lease_until=now+LEASE,
             next_retry_at=0, attempts=c["attempts"]+1, selected=[])
    return c


def _admission_delay(formats, observation, resume, now):
    """Only wait for a short, confirmed overload when no sibling can proceed."""
    with budget.ledger() as state:
        prior = state.get("campaigns", {}).get(os.environ["GITHUB_SHA"])
    if resume:
        if (not prior or prior["state"] not in WAIT or prior["lease_until"] > now
                or expired(prior, now) or prior["id"] != _identity(formats, observation)):
            return 0
    elif prior:
        return 0
    deadline = prior["next_retry_at"] if prior else 0
    pending = set(formats) - (prior or {}).get("approved", {}).keys()
    text = "text/" + budget.CREATIVE
    overload = Manager().overload_until(text)
    if (now < overload <= now + 900 and deadline <= overload and pending
            and all(text in budget._required_routes(d, budget._completed_stages(prior, d) if prior else set())
                    for d in pending)):
        deadline = overload
    elif not 0 < deadline - now <= 90:
        return 0
    if deadline + 1 >= budget.day_bounds(now)[1] or (prior and expired(prior, deadline + 1)):
        return 0
    return deadline - now + 1


def admit(formats, resume):
    now = time.time()
    observation = budget.snapshot(now)
    Manager().guard("automatic_recovery" if resume else None)
    delay = _admission_delay(formats, observation, resume, now)
    if delay:
        print(f"Staging admission: waiting {delay:.0f}s before rechecking eligibility", flush=True)
        time.sleep(delay)
        now = time.time()
        observation = budget.snapshot(now)
        Manager().guard("automatic_recovery")
    with budget.ledger() as state:
        if any(state.get(field, observation[field]) != observation[field] for field in ("key_sha256", "project_id")):
            raise budget.BudgetHold("Quota project changed")
        c = claim(state, formats, observation, resume, now)
        state.setdefault("project_id", observation["project_id"])
        state.setdefault("key_sha256", observation["key_sha256"])
        pending = [d for d in formats if d not in c["approved"]]
        held = os.getenv("STAGING_HELD_FORMATS", "").split(",")
        needed = [d for d in pending if d not in held]
        if not needed and pending:
            raise budget.BudgetHold("Preflight holds all remaining formats")
        if not pending:
            # A crash after final upload needs verification, not regeneration.
            move(c, "QUOTA_ADMITTED")
            move(c, "RUNNING")
            return []
    selected = budget.admit([d for d in needed if d != "youtube"] or ["youtube"], cycle=True,
                            campaign_id=c["id"])
    retry = cooldown(needed, c) if not selected else 0
    with budget.ledger() as state:
        c = current(state)
        c.update(selected=selected, day=budget.day_bounds(now)[0])
        if selected:
            for dest in selected:
                c["failures"].pop(dest, None)
            move(c, "QUOTA_ADMITTED")
            move(c, "RUNNING")
        else:
            move(c, "WAITING_FOR_PROVIDER" if retry else "WAITING_FOR_QUOTA")
            c.update(lease_until=0, next_retry_at=retry or state["reset"])
            if expired(c, now):
                move(c, "REQUIRES_OPERATOR_ACTION")
    return selected


def cooldown(destinations, campaign=None):
    routes = set()
    for dest in destinations:
        restored = budget._completed_stages(campaign, dest) if campaign else set()
        routes.update(budget._required_routes(dest, restored))
    with Manager().transaction() as health:
        return max((p["next_attempt"] for key, p in health["providers"].items()
                    if key in routes and p["circuit"] in ("OPEN", "HALF_OPEN")
                    and p["next_attempt"] > time.time()), default=0)


class TransferHold(WaitingForProvider):
    pass


def upload(files):
    """Use the runner's official Actions client, not cache or a release asset."""
    name = "checkpoint-" + uuid.uuid4().hex
    with tempfile.TemporaryDirectory() as folder:
        for i, path in enumerate(files):
            # Encrypt unpublished stems/footage. Authenticate chunk order and EOF.
            with Path(path).open("rb") as source, (Path(folder) / str(i)).open("wb") as target:
                cipher = _cipher()
                for block in iter(lambda: source.read(1024*1024), b""):
                    target.write(cipher.encrypt(block) + b"\n")
        try:
            result = subprocess.run(["node", "scripts/checkpoint.mjs", folder, name],
                                    capture_output=True, text=True, check=True, timeout=600)
            artifact_id = int(result.stdout.strip().splitlines()[-1])
        except (subprocess.SubprocessError, ValueError, IndexError):
            raise TransferHold("Stage upload unconfirmed") from None
    return dict(run=os.environ["GITHUB_RUN_ID"], artifact=name, id=artifact_id)


def download(ref, folder):
    try:
        result = subprocess.run(["gh", "run", "download", str(ref["run"]), "--name", ref["artifact"],
                                 "--dir", str(folder)], capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        raise TransferHold("Artifact download timed out") from None
    if result.returncode:
        if "no artifacts" in result.stderr.lower() or "no valid artifacts" in result.stderr.lower():
            return False
        raise TransferHold("Artifact download unavailable")
    return True


def restore(entry, paths):
    if entry.get("status") != "COMPLETE" or digest([entry["value"], entry["files"]]) != entry["sha256"]:
        return False
    if not entry["files"]:
        return True
    return _restore_files(entry, paths(entry["value"]))


def _restore_files(entry, outputs):
    with tempfile.TemporaryDirectory() as tmp:
        if not download(entry["artifact"], tmp):
            return False
        files = [Path(tmp)/str(i) for i in range(len(outputs))]
        if not all(p.is_file() for p in files):
            return False
        for file in files:
            with file.open("rb") as source, file.with_suffix(".plain").open("wb") as target:
                cipher = _cipher()
                for line in source:
                    try:
                        target.write(cipher.decrypt(line.strip()))
                    except InvalidToken:
                        return False
        plain = [f.with_suffix(".plain") for f in files]
        if [file_hash(p) for p in plain] != entry["files"]:
            return False
        for source, target in zip(plain, outputs):
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    return True


def stage(name, inputs, operation, paths=None, *, model=None, attempted_models=None):
    """JSON results live in the encrypted branch; binary files must be confirmed first."""
    if os.getenv("STUDIO_MODE") == "local" and os.getenv("STUDIO_STAGE_DIR"):
        from studio_ai import cached_stage
        return cached_stage(name, inputs, operation, paths)
    if not active():
        return operation()
    dest = os.environ["PRODUCTION_FORMAT"]
    key = digest([os.environ["GITHUB_SHA"], dest, name, inputs])
    with budget.ledger() as state:
        c = current(state)
        if c["lease_until"]-time.time() < 60:
            raise TransferHold("Worker lease ending")
        if c["state"] != "RUNNING" or dest not in c["selected"]:
            raise budget.BudgetHold("Stage outside admitted formats")
        old = c["stages"].get(key, {})
    try:
        if restore(old, paths):
            return old["value"]
    except TransferHold as exc:
        fail(dest, exc)
        raise
    with budget.ledger() as state:
        c = current(state)
        c["stages"][key] = dict(stage=name, format=dest, status="RUNNING", started=time.time(),
            input_sha256=key, version=c["sha"], attempts=old.get("attempts", 0)+1,
            provider="Gemini" if model else "local/retrieval", model=model, worker=c["worker"],
            completed=None, next_retry_at=None, failure=None, run_id=c["run_id"])
    try:
        value = operation()
        files = paths(value) if paths else []
        hashes = [file_hash(p) for p in files]
        output = digest([value, hashes])
        ref = upload(files) if files else {"artifact": "encrypted:"+output}
    except Exception as exc:
        fail(dest, exc, key, attempted_models=attempted_models)
        raise
    with budget.ledger() as state:
        c = current(state)
        if attempted_models:
            c["stages"][key].update(model=attempted_models[-1], attempted_models=attempted_models)
        c["stages"][key].update(status="COMPLETE", completed=time.time(), value=value,
                                 files=hashes, sha256=output, artifact=ref)
        c["failures"].pop(dest, None)
    return value


def fail(dest, exc, key=None, *, attempted_models=None):
    if not active():
        return
    status = budget.failure_status(exc)
    retry = cooldown([dest]) if isinstance(exc, WaitingForProvider) else 0
    if status == "REQUIRES_REVIEW":
        status = "FAILED_PERMANENT"
    if getattr(exc, "permanent", False):
        status = "REQUIRES_OPERATOR_ACTION"
    with budget.ledger() as state:
        c = current(state)
        retry = retry or (state["reset"] if status == "WAITING_FOR_QUOTA" else time.time()+300)
        entry = c["stages"].get(key, {})
        if attempted_models:
            entry.update(model=attempted_models[-1], attempted_models=attempted_models)
        entry.update(status=status, failure=type(exc).__name__, next_retry_at=retry)
        prior = c["failures"].get(dest, {})
        if prior.get("worker") == budget.worker() and (
                prior["failure"] == type(exc).__name__ or
                (prior["status"] in STOP and type(exc) is RejectedOutput)):
            return
        c["failures"][dest] = dict(status=status, stage=entry.get("stage", "generation"),
            model=entry.get("model"), failure=type(exc).__name__, next_retry_at=retry, worker=budget.worker())


def conclude(c, now):
    missing = set(c["formats"]) - c["approved"].keys()
    errors = [v for d,v in c["failures"].items() if d in missing]
    if any(e["status"] == "FAILED_PERMANENT" for e in errors):
        move(c, "FAILED_PERMANENT")
    elif any(e["status"] in STOP for e in errors) or (missing and expired(c, now)):
        move(c, "REQUIRES_OPERATOR_ACTION")
    elif not missing:
        move(c, "READY_FOR_REVIEW")
    else:
        move(c, "PARTIALLY_COMPLETED" if c["approved"] else
             "WAITING_FOR_PROVIDER" if any(e["status"] == "WAITING_FOR_PROVIDER" for e in errors)
             else "WAITING_FOR_QUOTA")
        c.update(next_retry_at=max((e["next_retry_at"] for e in errors), default=now+300), lease_until=0)


def summary(c):
    missing = sorted(set(c["formats"]) - c["approved"].keys())
    status = ("COMPLETE" if c["state"] == "STAGING_COMPLETE" and not missing and c.get("proof") else
              "FAILED" if c["state"] in STOP or expired(c, time.time()) else "PARTIAL" if c["approved"] else "WAITING")
    retry = max(c["lease_until"], c["next_retry_at"]) if status in ("WAITING", "PARTIAL") else 0
    return f"STAGING {status}", dict(campaign_id=c["id"], sha=c["sha"], requested=c["formats"],
        proof=c.get("proof"), deferred=c.get("deferred", {}),
        editorial_attempts=[{"format": e["format"], "models": e["attempted_models"], "status": e["status"]}
                            for e in c.get("stages", {}).values() if e.get("attempted_models")],
        approved=sorted(c["approved"]), missing=missing, artifacts=c["approved"], state=c["state"],
        failures=c["failures"], retry_eligible=c["state"] in WAIT and not expired(c, time.time()) and retry <= time.time(),
        next_retry_at=datetime.fromtimestamp(retry, timezone.utc).isoformat() if retry else None,
        reservation_id=c["reservation_id"], production_authorized=False)


def freeze():
    """Called only after upload-artifact confirms the immutable delivery bundle."""
    import daily_delivery as delivery
    plan_path = delivery.BUNDLE / "plan.json"
    plan = delivery.read(plan_path)
    with budget.ledger() as state:
        c = current(state)
        if plan["destinations"] != c["selected"] or c["state"] != "RUNNING":
            raise ValueError("Unexpected staging bundle")
        for dest in c["selected"]:
            role = ROLES[dest]
            if role not in plan:
                continue
            if state["jobs"][f"{budget.worker()}:{dest}"]["status"] != "APPROVED":
                raise ValueError("Missing format approval")
            c["approved"][dest] = dict(hash=delivery.approved_hash(plan, role), metadata=digest(plan[role]),
                plan=file_hash(plan_path),
                artifact=os.environ["DELIVERY_ARTIFACT"], run=c["run_id"], id=int(os.environ["FROZEN_ID"]))
            if dest == "instagram":
                c["episode"] = delivery.read(delivery.BUNDLE/"story-production.json")
            c["failures"].pop(dest, None)


def verify_bundle(folder, ref, dest):
    import daily_delivery as delivery
    from short_inventory import bundle
    role = ROLES[dest]
    if file_hash(folder / "plan.json") != ref["plan"]:
        raise ValueError("Stored plan changed")
    plan = delivery.read(folder / "plan.json")
    if (dest not in plan["destinations"] or not plan[role].get("sidecars")
            or (plan.get("brand_version"), plan.get("render_review_version"), plan.get("seo_version")) != (2, 1, 1)):
        raise ValueError("Unverified release contract")
    with bundle(folder):
        if delivery.approved_hash(plan, role) != ref["hash"]:
            raise ValueError("Release differs from approval")
        delivery.validate_subtitles(folder / f"{role}.mp4")
        delivery.validate(folder / f"{role}.mp4", role != "long")
    return plan[role]


def verified_items(c, target=None, destinations=()):
    results = {}
    for dest, ref in c["approved"].items():
        role = ROLES[dest]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            try:
                if not download(ref, folder):
                    continue
                results[role] = verify_bundle(folder, ref, dest)
            except (ValueError, KeyError, FileNotFoundError, subprocess.CalledProcessError):
                continue
            if target and dest in destinations:
                for path in folder.iterdir():
                    if path.name.startswith(role+".") or (role == "long" and path.name == "thumbnail.jpg"):
                        shutil.copyfile(path, target/path.name)
    return results


def finalize():
    with budget.ledger() as state:
        c = current(state, owner=False)
    if c["worker"] != budget.worker():
        raise budget.BudgetHold("No admission for this execution")
    if c["state"] == "RUNNING":
        items = {}
        try:
            items = verified_items(c)
        except TransferHold:
            with budget.ledger() as state:
                c = current(state)
                # An unavailable sibling artifact must not make a rejected take retryable.
                if any(f["status"] in STOP for dest, f in c["failures"].items() if dest not in c["approved"]):
                    conclude(c, time.time())
                else:
                    move(c, "WAITING_FOR_PROVIDER")
                    retry = max([time.time()+300, *(f["next_retry_at"] for f in c["failures"].values())])
                    c.update(next_retry_at=retry, lease_until=0)
            return c
        with budget.ledger() as state:
            c = current(state)
            for dest in list(c["approved"]):
                if ROLES[dest] not in items:
                    del c["approved"][dest]
                    c["failures"][dest] = dict(stage="artifact", status="WAITING_FOR_PROVIDER",
                                               next_retry_at=time.time()+300)
            terminal = any(f["status"] in STOP for f in c["failures"].values())
            for dest in c["selected"]:
                if dest not in c["approved"] and dest not in c["failures"]:
                    if terminal:
                        c.setdefault("deferred", {})[dest] = {"reason": "terminal_campaign_failure"}
                        continue
                    status = state["jobs"][f"{c['worker']}:{dest}"]["status"]
                    wait = status if status in WAIT else "WAITING_FOR_PROVIDER"
                    c["failures"][dest] = dict(stage="interrupted",
                        status="FAILED_PERMANENT" if status == "REQUIRES_REVIEW" else wait,
                        next_retry_at=state["reset"] if wait == "WAITING_FOR_QUOTA" else time.time()+300)
            conclude(c, time.time())
        if c["state"] == "READY_FOR_REVIEW":
            proof = dict(sha=c["sha"], campaign_id=c["id"], artifacts=c["approved"],
                         hashes={role: item["sha256"] for role,item in items.items()})
            path = model_routing.STATE_DIR/"staging-validation.json"
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(proof))
            tmp.replace(path)
            checkpoint(path, repo=os.environ["QUOTA_STATE_GIT"])
            with budget.ledger() as state:
                c = current(state)
                move(c, "STAGING_COMPLETE")
                c.update(lease_until=0, proof=digest(proof))
    return c


def report():
    label = "STAGING FAILED"
    details = dict(sha=os.getenv("GITHUB_SHA"), requested=enabled_formats(), production_authorized=False)
    reason = os.getenv("ADMISSION_REASON", "")
    try:
        if os.getenv("ADMISSION_OUTCOME") == "skipped":
            details["admission"] = "Admission was skipped; check the first failed workflow step."
            raise budget.BudgetHold("Staging did not reach admission")
        # Admission holds do not transfer ownership. Report the existing campaign
        # read-only; a different worker must never promote or fail its outputs.
        with budget.ledger() as state:
            if details["sha"] not in state.get("campaigns", {}):
                details["admission"] = reason or "No staging campaign for this revision; check admission."
                raise budget.BudgetHold("Missing staging campaign")
            previous = current(state, owner=False)
        if previous["worker"] != budget.worker():
            label, details = summary(previous)
            if reason == "Campaign leased or retry not yet eligible" and previous["state"] not in STOP and not expired(previous, time.time()):
                label = "STAGING PARTIAL" if previous["approved"] else "STAGING WAITING"
                details["action"] = "Resume with both dry_run and resume_staging checked after next_retry_at."
            else:
                label = "STAGING FAILED"
                details["action"] = ("Use dry_run=true and resume_staging=true for the existing campaign."
                                     if reason.startswith("Existing campaign:") else "Check the admission step.")
            details["admission"] = reason
            c = previous
        else:
            c = finalize()
            label, details = summary(c)
            if (os.getenv("GITHUB_OUTPUT") and label in ("STAGING WAITING", "STAGING PARTIAL")
                    and "instagram" in details["missing"]
                    and (c["state"] == "WAITING_FOR_PROVIDER" or
                         c["failures"].get("instagram", {}).get("status") == "WAITING_FOR_PROVIDER")):
                with open(os.environ["GITHUB_OUTPUT"], "a") as output:
                    print("offline_preview=true", file=output)
        with budget.ledger() as state:
            details["quota"] = {k: v["status"] for k,v in state["jobs"].items()
                                if v.get("reservation_id") == c["reservation_id"]}
            if label == "STAGING COMPLETE":
                proof = json.loads((model_routing.STATE_DIR/"staging-validation.json").read_text())
                if (digest(proof) != c["proof"] or proof["sha"] != os.environ["GITHUB_SHA"]
                        or c["approved"] != proof["artifacts"] or set(c["approved"]) != set(enabled_formats())):
                    raise ValueError("Incomplete proof")
    except Exception as exc:
        label = "STAGING FAILED"
        if "admission" not in details and budget._path().exists():
            saved = json.loads(budget._path().read_text()).get("campaigns", {}).get(os.getenv("GITHUB_SHA"))
            if saved and saved.get("id"):
                _, details = summary(saved)
        details["error"] = type(exc).__name__
        details["action"] = details.get("admission") or "Check admission, artifact transfer and encrypted state before resuming."
        if checkpoint_failure() or budget._path().with_suffix(".unconfirmed").exists():
            details = dict(sha=os.getenv("GITHUB_SHA"), production_authorized=False,
                           error=checkpoint_failure() or "CHECKPOINT_UNCONFIRMED",
                           action="Check the first checkpoint error. Restore the confirmed state on a fresh worker; "
                                  "do not rely on this worker's local quota or retry time.")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as stream:
        print(f"## {label}\n```json\n{json.dumps(details, indent=2)}\n```", file=stream)
    if label != "STAGING COMPLETE":
        hint = details.get("admission") or details.get("error") or details.get("state", "")
        if details.get("failures"):
            hint += "; " + ", ".join(f"{dest}: {failure['status']}" for dest, failure in
                                     sorted(details["failures"].items()))
        print(f"::error::{label} - {hint}; next retry UTC: {details.get('next_retry_at') or 'not scheduled'}. "
              "See campaign summary. No publication approval.")
        raise SystemExit(1)


def authorized():
    """Production requires an operator binding to this specific reviewed staging proof."""
    if (not budget.zero_mode() or os.getenv("DRY_RUN") != "false" or os.getenv("ENABLE_VALIDATED_PRODUCTION") != "true"
            or os.getenv("ENABLE_AUTONOMOUS_PUBLISHING") != "true"):
        raise budget.BudgetHold("Explicit production authorization missing")
    state = json.loads((model_routing.STATE_DIR/"budget-staging.json").read_text())
    c = current(state, owner=False)
    proof = json.loads((model_routing.STATE_DIR/"staging-validation.json").read_text())
    observation = budget.snapshot(time.time())
    production = model_routing.STATE_DIR/"budget-production.json"
    if production.exists():
        previous = json.loads(production.read_text())
        if any(previous.get(field, observation[field]) != observation[field] for field in ("key_sha256", "project_id")):
            raise budget.BudgetHold("Production project changed; reconcile before release")
    if (c["state"] != "STAGING_COMPLETE" or proof["sha"] != os.environ["GITHUB_SHA"]
            or proof["campaign_id"] != c["id"] or c["proof"] != digest(proof)
            or c["proof"] != os.getenv("AUTHORIZED_STAGING_PROOF")
            or c["approved"] != proof["artifacts"] or set(enabled_formats()) != set(c["approved"])
            or proof["hashes"] != {ROLES[d]: a["hash"] for d,a in c["approved"].items()}
            or observation["project_id"] != os.getenv("GEMINI_PROJECT_ID")
            or observation["project_id"] == state["project_id"] or observation["key_sha256"] == state["key_sha256"]):
        raise budget.BudgetHold("Production proof, identity or approved hashes differ")
    return c


def check_remaining(journal, destinations):
    c = authorized()
    release = journal.get("campaign_releases", {}).get(c["id"], {})
    if any(dest in release.get("receipts", {}) for dest in destinations):
        raise budget.BudgetHold("Already published this approved release; no new cycle claimed")
    if journal.get("pending") and journal["pending"].get("campaign_id") != c["id"]:
        raise budget.BudgetHold("Reconcile a different pending campaign first")


def promote(journal, day, destinations, folder):
    c = authorized()
    if (journal.get("pending") or journal.get("preparing") or any(journal.get("queues", {}).values())
            or journal.get("paused_jobs") or journal.get("paused_inventory")):
        raise budget.BudgetHold("Reconcile pending inventory before promoting staged media")
    if not set(destinations) <= c["approved"].keys():
        raise budget.BudgetHold("Unapproved destinations")
    folder.mkdir(exist_ok=True)
    items = verified_items(c, folder, destinations)
    if len(items) != len(c["approved"]):
        raise budget.BudgetHold("Approved staging artifacts unavailable")
    plan = dict(day=day, destinations=destinations, campaign_id=c["id"], errors=[], brand_version=2,
                render_review_version=1, seo_version=1, cycle_id=journal["cycle"]["cycle_id"])
    for dest in destinations:
        role = ROLES[dest]
        plan[role] = items[role]
    (folder/"plan.json").write_text(json.dumps(plan))


def authorize_delivery(journal, plan, destinations, freeze_only):
    import daily_delivery as delivery
    from instagram_story_engine import InstagramStoryEngine
    c = authorized()
    if (plan.get("campaign_id") != c["id"] or plan["errors"] or
            set(destinations) != set(journal["cycle"]["destinations"]) or
            set(plan["destinations"]) != set(destinations)):
        raise budget.BudgetHold("Incomplete or unrelated production plan")
    releases = journal.setdefault("campaign_releases", {})
    release = releases.setdefault(c["id"], dict(state="STAGING_COMPLETE", formats=c["formats"], receipts={}))
    for dest in destinations:
        role = ROLES[dest]
        approved = c["approved"][dest]["hash"]
        if (dest in release["receipts"] or delivery.approved_hash(plan, role) != approved
                or digest(plan[role]) != c["approved"][dest]["metadata"]
                or any(r.get("sha256") == approved for other in releases.values() for r in other["receipts"].values())
                or approved in journal.get("media_history", []) or any(
                    r.get("sha256") == approved for r in journal.get("last_receipts", {}).values())):
            raise budget.BudgetHold("Previously published or unauthorized media")
        previous = journal.get("pending", {}).get("receipts", {}).get(dest)
        if previous and (not previous.get("id") or previous["sha256"] != approved):
            raise budget.BudgetHold("Reconcile ambiguous receipt before any further upload")
        if not previous:
            Manager().guard("instagram_publishing" if dest == "instagram" else "youtube_publishing")
    if "instagram" in destinations:
        engine = InstagramStoryEngine()
        state = engine.load_state()
        item = plan["vertical"]
        if not state or (state["series_id"] != item["series_id"] and not engine.remaining_parts(state)):
            state = next(e["value"] for e in c["stages"].values()
                         if e["stage"] == "story_bible" and e["status"] == "COMPLETE")
        receipt = journal.get("pending", {}).get("receipts", {}).get("instagram", {})
        advanced = bool(receipt.get("id") and state.get("published") and
                        state["published"][-1].get("media_id") == receipt["id"] and
                        state["next_part_index"] == item["part_number"])
        if state["series_id"] != item["series_id"] or (
                state["next_part_index"]+1 != item["part_number"] and not advanced):
            raise budget.BudgetHold("Series cursor requires reconciliation")
        if freeze_only and not advanced:
            state["pending_episode"] = c["episode"]
            state["casting"] = c["episode"]["casting"]
            engine.save_state(state)
    if release["state"] == "STAGING_COMPLETE":
        move(release, "PRODUCTION_AUTHORIZED")
    if not freeze_only:
        move(release, "PUBLISHING")


if __name__ == "__main__":
    report()
