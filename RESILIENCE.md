# Campaign and provider recovery

## Work during a Gemini outage

Run `source .venv/bin/activate` and `python offline_pilot.py` to watch the
repository's six-scene Third Bell pilot without any cloud calls or credentials.
Use FFmpeg, Pillow with RAQM and either the installed macOS Vani voice or
eSpeak NG with Tamil (`ta`). The output is `temp/offline-preview/third-bell-preview.mp4`.
This is a watermarked storyboard for checking pacing, script and visuals.
Its captions are from the script, not recognized speech. It never becomes a
release, fixes a failed review or changes a campaign, quota or episode cursor.
It always shows the pilot, not necessarily the pending episode.

For the 1080x1920 character animation, update the virtual environment with
`python -m pip install -r requirements.txt`, then run `python motion_preview.py`. The
separate `temp/offline-preview/third-bell-motion.mp4` is also preview only.

`python motion_preview.py --neural` sends the pilot lines to Microsoft Edge
TTS for an optional Tamil dub. It caches speech only under
`temp/offline-preview/preview-voices` and produces `third-bell-neural.mp4`
beside the offline cut. Neither voice nor mix is a release checkpoint.
Use `python motion_preview.py --dramatic` for the scene-directed preview.

## Release animation

The vertical renderer shares the artwork, not preview media. It checks motion
before synthesis and renders directed footage against verified speech, using
cue timing and interpolating cuts within a phrase. Final footage still needs
coverage, provenance, bilingual captions and review of the finished export.
The pilot's 22 shots require matching copy, cast, setting and visual queries.
Later Third Bell episodes can use single-character cinema portraits of Meena
or Ravi with the original cast bible. New scenes include constrained vector
layers and timed poses in the same script request. Named shapes can be
reused but cannot be redefined within an episode. There is no code evaluation.

Shorts use the same layered renderer and beat cards. An explicitly directed
`diagram` with `moon crater closeup` or `moon synchronous rotation` can use
original illustrative motion when the cited notes match. This selection
is not factual approval. Diagrams
are not to scale and are not presented as real footage.

For vertical content, missing direction, a changed recurring prop, repeated
compositions and camera-only motion block rendering instead of substituting
stock. Custom scenes are sampled without camera, scenery or idle animation
inside the action area before speech. These checks do not prove visual quality.
Review both finished exports muted against the benchmark for physical contact,
clear cause and effect, consistent characters, expressive movement and
appropriate detail before authorizing any publication. A prior stock-only
story draft needs new art direction. Long-form footage requirements are unchanged.

For an optional Actions copy set repository variable
`ENABLE_OFFLINE_PILOT_PREVIEW=true`. When a dry-run worker reports a provider
wait with Instagram outstanding, the job can generate the storyboard with
eSpeak NG and retain it for one day. This uses runner time and storage; keep
overages disabled. It does not turn the failed proof step green.

In staging, completed editorial requests are checkpointed against the exact
prompt, schema and threshold within the current revision and destination.
For a transient Shorts topic failure the worker can use an unused local
evergreen question. It must still retrieve sources, select evidence and pass
all mandatory reviews. A rendered vertical can continue to review while text
generation is cooling down. A missing or invalid artifact still needs the
original provider; no held route is forced open. Final speech, factual,
audiovisual and SEO checks have no offline approval path.

## Resuming staging

The Actions workflow sets `STAGING_CAMPAIGN=true`. Start a verified dry run
on main with `resume_staging=false`. For an interrupted campaign dispatch on
the **same revision** with both `dry_run=true` and `resume_staging=true`.
Do not use a second new admission or edit the ledger. Empty, stale or
incompatible project observations fail closed. An old pre-campaign run is
not resumable. A campaign is one release set, not an endless source of new
posts. A completed set cannot be admitted again for the same SHA.

`CREATED -> PREFLIGHTED -> QUOTA_ADMITTED -> RUNNING` leads to
`WAITING_FOR_PROVIDER`, `WAITING_FOR_QUOTA`, `PARTIALLY_COMPLETED` or
`READY_FOR_REVIEW`. Waiting/partial work returns through preflight after its
deadline. Permanent quality rejections and operator holds are terminal.
`READY_FOR_REVIEW -> STAGING_COMPLETE` requires verified artifacts for every
format and a confirmed encrypted marker. Review the files yourself before
authorizing anything. The production journal separately records
`PRODUCTION_AUTHORIZED -> PUBLISHING -> PUBLISHED` using the same campaign ID.
Published denotes platform receipts, not independently verified visibility.

- `campaign.py` binds SHA, staging project/key fingerprint, formats and voice
  and ASR policy. A single reservation spans worker leases. Within the same
  Pacific day, used requests are never returned. A fresh observation is needed
  after reset. The worker also tracks its own daily ceiling and rolling minute
  window. Remaining balances must be genuine; this is not a live quota API.
- A single Actions concurrency group, lease checks, file locks and ordinary
  non-force state pushes serialize workers. Leases last at most four hours,
  with per-job reservations expiring no later than Pacific midnight. Recovery
  stops after eight admitted workers or seven days, whichever comes first.
- Review `STAGING WAITING`, `STAGING PARTIAL` or `STAGING FAILED` in the job
  summary. These all exit nonzero. The first two can resume if eligible.
  Inspect the failure stage/model and timestamp; don't repeatedly dispatch.
  A catastrophic runner loss may leave no summary; wait for lease expiry.
- Optional `ENABLE_STAGING_RECOVERY=true` enables the lightweight half-hour
  check in `staging_recovery.yml`. It needs Actions write permission to dispatch
  the existing workflow. It reads encrypted state and observation metadata,
  checks for busy workflows and sends only dry-run resume requests. No model
  health queries. The delivery job rechecks credentials, actual reservations,
  circuit health, production calendar and flags. The checker also caps recent
  dispatches per SHA, including manual runs, to avoid preflight loops.
- Small JSON stage outputs live in encrypted staging state. Binary intermediate
  files are encrypted in chunks and uploaded with the official Actions client.
  The encrypted ledger records content hashes and immutable artifact pointers
  after upload. On restart, transient transfer errors wait; missing or corrupt
  artifacts are not accepted. Valid downstream results may skip earlier stages.
  Final review bundles are ordinary Actions artifacts as before. Retention:
  14 days, not permanent archival storage. Keep paid overages disabled.
- No new creative or voice fallback is approved. Add a candidate only after
  independent quality benchmarking, model-specific accounting, and approval
  for the task. Tests use an injected candidate, not real quality evidence.
- Staging health is stored in `staging-resilience.json.enc`. Production
  emergency and provider disable flags still apply. Never clear a ledger
  to resolve an authentication, storage, or quota issue.

## Existing provider controls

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
