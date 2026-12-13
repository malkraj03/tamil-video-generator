# Provider recovery: first rollout

The scheduler owns the release; the media stages own output validation. The
manager admits **repeatable generation operations**, not publication side
effects. A successful fallback still needs the normal schema, speech, footage,
editorial and final-file gates. No control disables these gates.

| Boundary | Behaviour in this increment |
| --- | --- |
| Script, story, captions, alignment and AV model requests | Independent circuits per stage/model. Check persisted eligibility before each attempt; validate output before crediting success. A valid editorial rejection is not a provider outage. |
| Grounded research | Switch among configured search-capable models; don't accept missing evidence. |
| Narration | Use a validated cached chapter before a network call. Otherwise switch among configured same-voice routes. A 429 does not get another immediate speech request even if there is no fallback. |
| Stock footage | Search configured licensed sources. Empty search is not an outage; invalid motion coverage still blocks the render. |
| YouTube/Instagram | Operator controls gate new uploads. Existing pre-send journal, artifact fingerprints, receipts and ambiguous-send reconciliation remain authoritative. Never issue a publishing probe. |
| Other stages | Rendering, score mixing, staging, file-transfer calls and alerts retain their existing policies. They are not all migrated to this manager. |

**Recovery.** Three consecutive transient failures open a circuit by default.
Rate limits open immediately. Honour `Retry-After` (seconds or HTTP date) as a
lower bound; classified quota exhaustion without a reset waits at least a day.
Configuration and billing holds require operator correction, not timer-based
retries. Malformed content can move to another compatible route without
declaring the whole provider down. Only coarse failure categories and status
codes are saved, never raw errors, prompts, URLs or credentials.

On the next eligible job after cooldown, a single leased half-open request is
admitted, even if an older timed preference favours a fallback. For Gemini
models check availability first; then require successful actual work. Two
successful probes restore normal routing; a failed probe increases the
cooldown. A crashed probe can be reclaimed after its lease. Old workers cannot
close a newer circuit. Recovery is **demand-driven**, not a polling daemon.

**Operations.** Use the `Resilience controls` manual workflow on the default
branch after deployment and initial creation of `automation-state`. `status`
does not generate content or publish. Examples of operator actions:

```
disable speech/<model-name>
policy footage/pixabay threshold=3 cooldown=600 maximum=21600 probes=2
reset footage/pixabay
disable instagram_publishing
enable emergency_shutdown
disable emergency_shutdown
```

`enable` changes the operator flag; `reset` permits a recovery probe but does
not declare the service healthy. The workflow and production use the same
Actions concurrency group: a controls run **waits for the active run**, it is
not a mid-flight kill switch. GitHub can replace a pending concurrency job;
this is not a durable job queue. Only authorised repository operators should
have workflow dispatch access.

The manager snapshots changes in the existing encrypted state branch and uses
an OS file lock for local processes. This design requires the current
single-active-runner topology. A storage failure blocks further admission on
that working copy; a fresh runner must restore the confirmed snapshot. A
healthy success timestamp is checkpointed at most once per five minutes unless
recovering. There is no transaction spanning Git, the provider and a platform
receipt, nor a promise of exactly-once external execution.

**Next releases (not implemented here):**
1. Phase 2: transactional jobs/outbox, delayed and dead-letter queues, lease
   fencing across hosts, retained intermediate shot artifacts and audited replay.
   Migrate old pending receipts without making an upload during migration.
2. Phase 3: per-account cost and quota budgets, metrics and resource dashboard,
   additional independent providers with explicit compatibility profiles.
3. Phase 4: staging-only crash, restart, load and operator-control drills.
   Exercise broker/database outages once those dependencies exist. Do not
   simulate ambiguous publication against a real social account.
