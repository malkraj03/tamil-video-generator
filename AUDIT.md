# Scheduled release audit - hold for real playback

## 2026-12-18 - campaign recovery after run 218

Base: clean checkout, `origin/main` and remote main all matched
`30004e4cc87f66f52201935e7a4f18cf667b4370`. Identify this change with
`git log -1 --format=%H -- test_campaign.py`. This supersedes the historical
workflow descriptions below. No staging or publishing approval is implied.

**Observed:** [218](https://github.com/malkraj03/tamil-video-generator/actions/runs/50280305743)
was a manual dry run. The public annotation reported Instagram `text` route
exhaustion with HTTP 503. Only the transport probe was listed. The public
record does not identify the exact prompt, retry count, actual debit or
whether the Short was admitted. No exact provider outage duration is known.

**Failure chain at the base SHA:**

1. `free_tier.routes` selected a single model per task. `RouteWindow` orders
   eligible models; it cannot make an unapproved model eligible. `Manager.run`
   already backed off 503s and used exclusive half-open probes. Staging set
   `QUOTA_STATE_GIT`, not `AUTOMATION_STATE_GIT`: `daily_state.save` did not
   push its provider health updates. No recovery trigger read a next retry.
2. The budget journal charged before network I/O, but admission was indexed by
   SHA/day and worker. It could not transfer the original unspent reservation.
   The cache carried some WAVs, cues and used topics, not a verified chain of
   scripts, research, licensed footage, reviewed media and SEO outputs.
3. `daily_delivery.prepare` emitted `waiting=true` then returned normally.
   Freeze and validation skipped on waiting; no final assertion checked
   the durable proof. A green job was therefore possible with zero releases.
4. The production marker checked SHA and format presence, not that live media
   matched human-reviewed files. Live inventory could generate new outputs.
   The new Actions path promotes only exact approved files. Existing queue
   and ambiguous receipt conflicts stop promotion rather than drain silently.

**Evidence:** 190 offline tests passed (173 prior, 17 campaign). Simulated
workers used separate directories, encrypted state snapshots, a fake artifact
transport and a fake clock. Tests covered 408/500/502/503/504, 429, retry
delays, lost workers, expired leases, stale observations, one-time debits,
quality holds, missing and tampered media, proof checks and promotion. In
the 503 scenario the second worker reclaimed six of seven creative requests
for Instagram, kept the Short pointer, and verified both fixture bundles.
This is NOT a live Actions run or real playback. The campaign test mocks
FFmpeg and model responses; existing release tests separately exercise FFmpeg.
Both workflows passed actionlint; the MIT `@actions/artifact` 6.3.1 ES module
passed a local load check, not an Actions upload. No live alternative model
benchmark; no new route enabled. No Gemini quota spent by these tests.

**Open:** validate runner artifact upload/download, scheduled dispatch permission,
real editorial and speech review, actual playback, human authorization and
separate production project on the new SHA. Stage persistence starts with
this revision; old ephemeral work cannot be reconstructed. A crash between a
provider response and a confirmed checkpoint may require a charged replay.

## 2026-12-18 - incident 216, no release approval

Clean local and remote `main` matched `c071c71e2643829557830c7f30b2a1eae7ec6817`
before this fix. Identify the fix with `git log -1 --format=%H -- test_release_recovery.py`.
This entry supersedes earlier audit results for this incident.

- [Run 216](https://github.com/malkraj03/tamil-video-generator/actions/runs/50269898032)
  was a manual dry run. Transport preflight and quota admission passed; generation
  failed. The only listed artifact was `probe-1.mp4` (synthetic transport test).
  Log and artifact downloads required authentication. No rejected JSON, approved
  script, topic, query, subtitle track or recognition result was available.
  Cache `generation-true-50269898032-1` (12353032477) covers speech, validated
  cues and used topics; its contents were not accessible. No release checkpoint
  step ran. Do not attribute local December 12 material to this incident.
- Shorts: the selector returned three IDs, not proof that only three sentences
  existed. `RejectedOutput` was already a `ValueError` eligible for one topic
  fallback; the public log does not identify the failing attempt. Both evergreen
  entry points now use bounded ranked retrieval and one expanded selection on
  sparse evidence, never an approval on abstention. Up to two searches and four
  full extracts per round, one optional fixed NASA/NOAA source on the first.
  Page diversity is not independent verification. A local read-only smoke check
  for "How does a steam engine work?" returned 8 pages / 46 candidate sentences
  using the system CA bundle; default Python trust intermittently failed TLS.
  This was not model selection or factual approval.
- Reel: `daily_delivery.story` surfaced a rejection, not a diagnosis of TTS vs
  recognition. The callback was wired but cached failed original/pickup WAVs
  could be reused. Exact normalized tokens now gate captions; a narrower number
  vocabulary deliberately holds ambiguous/unrecognized forms. Long single-voice
  stories can use two scene groups with a third reserved request for repair.
  One pickup per failed group, no bypass of the format reservation. Diagnostics
  report differences, not definitive name extraction or proof of a misreading.
  Staging diagnostic JSON is separate from release media, retained three days.
- Independent check: [faster-whisper 1.2.1](https://github.com/SYSTRAN/faster-whisper)
  and [multilingual Base](https://huggingface.co/Systran/faster-whisper-base)
  are MIT licensed. Local CPU int8, two threads, Tamil, beam 3, FFmpeg PCM
  (PyAV 19 direct file decoding was incompatible). Model weights 145,217,532
  bytes. On the **older** `ig_20261212_142148_combined.mp3` voice mix (84.48 s),
  58.32 s after model load and 774 MiB peak RSS on macOS Python 3.12.
  NFC/case/punctuation-normalized word edit distance vs the Reel manifest was
  155/158 (98.1%); no exact English terms, unreliable names and missed `24`.
  Script-relative error, not human-transcribed WER. Linux x86-64 dependency
  resolution passed, not a runner benchmark. **Not suitable as a default.**
  `ENABLE_INDEPENDENT_TAMIL_ASR=true` opts into a veto only. Locally set
  `TAMIL_ASR_MODEL_DIR` to a provisioned model. Absence when requested or
  disagreement holds the recording; never overrides Gemini or script checks.
- Offline release suite: **173 passed** including 18 incident regressions.
  This did not spend Gemini quota. No new staged MP4s, same-SHA approval,
  human playback, production balance verification, dispatch or receipts.
  The pre-216 observation cannot establish the post-failure balance. Both
  formats require a combined 16 creative, 22 structured and 6 speech requests
  plus configured headroom after ledger accounting. Verify the actual project
  balances and controls independently before any dispatch.

## Historical audit

Inspected clean `main` at `6254fe7c804ab9cbbe6e7b5e5c102b8c48e51704`.
The fixes and offline evidence below belong to the revision introducing this
section (`git log -1 --format=%H -- AUDIT.md` for this release). Compare
`git rev-parse HEAD` with the Actions run SHA and check `git status --short`.
Prior checkpoints below are historical, not approval for this revision.

## Execution map

`generate_video.yml` runs a names-only check on push. Scheduled and manual
delivery share one concurrency group. `daily_cycle.check_schedule` reads the
encrypted deadline; `daily_state` restores the private journal. `daily_cycle.cli`
plans work. Staging calls `production_budget.staging_preflight`, `action_plan`,
`daily_delivery.prepare`, then `staging_checkpoint` after artifact upload.
It does not exercise live queue selection or platform authorization.

Live A uses `short_inventory.build` twice, commits immutable artifact pointers,
then `select`, `verify` and `publish_one`. `fact_short.produce` selects a
category, retrieves evidence via `GeminiEngine.research_topic` and writes a
five-beat Short. `automation_runner.run_instagram_pipeline` uses
`InstagramStoryEngine.expand_next_part` and the pending story handoff.
Both use `editorial_review.review_vertical`, `instagram_reel_engine`,
licensed motion, connected speech, recorded captions and a scored mix.
Live B uses `generate_once._editorial_plan`, `run_pipeline`, `VideoEngine.compose`
and the documentary work artifact; `make_excerpt=False` on this path.
`daily_delivery.pack` reviews the final bytes, then `seo_package.make_package`
audits destination-specific copy. Long deliveries use `freeze` and `deliver`.
`publish_prepared._publish_once` and the Meta before-publish checkpoint
protect uncertain writes. A receipt is not proof of public visibility.

`main.py`, `scheduler.py`, `cloud_run_app.py`, `cloud_scheduler*.py`,
the standalone `automation_runner` CLI, opening-excerpt Short and optional
3D premiere are not the current A/B worker. `test_pipeline.py` is an older
manual provider harness, not part of the offline suite. Do not run competing
schedulers. `resilience-controls.yml` manages operator holds; the separate
schedule-health workflow can change the SHA, requiring fresh validation.

## Findings in priority order

| Priority | File / function and cause | Change or remaining action |
| --- | --- | --- |
| P0 | `daily_cycle.py:cli` claimed a live slot before checking proof. | Check same-SHA authorization before claim. Existing deadlines still apply. Quota holds after a valid claim still consume that slot. |
| P0 | `daily_delivery.py:_brand_assets` packed failed files beside approved ones. | Move rejected staging work outside the artifact; preserve redacted diagnostics. `deliver` rejects an Actions dry run. |
| P0 | `daily_delivery.py:approved_hash` checked MP4 and copy but not the SRT pair or review bytes. | New `pack` entries hash both SRTs and the report. Historical bundles retain their original contract. |
| P0 | `natural_speech.py:synthesize` and `generate_once.py:run_pipeline` wrapped provider holds like review failures. | Propagate holds in free mode; `prepare` uses the same failure classification for B. No changes to debit, model or cooldown policy. |
| P1 | `caption_engine.py:_transcribe_one` could miss silence under a music bed; `render_review.py` did not compare SRTs. | Detect five seconds of silence on isolated speech, retain bounded pickup, check phrase timing, translation presence and end coverage. Send both texts for final review. Five-second caption gaps warrant inspection; not word sync. |
| P1 | `generate_once.py:_prepare_content` did not retain documentary footage provenance. | `visual_engine.py:footage_manifest` checks distinct bytes and source/license strings for all formats before speech. Verify restored records against content hashes. Older work lacking evidence must be reconciled, not silently reset. |
| P1 | `fact_short.py:validate_sheet` accepted punctuation variants and repeated narration. `GeminiEngine.generate_topic` could spend creative quota on a trend with no free verification route. | Reject duplicates; skip ungroundable trend leads in free mode. `editorial_review.approve` challenges superficial alternatives. |
| P1 | `instagram_reel_engine.py:render_instagram_reel` omitted category for voice choice. `instagram_story_engine.py:_check_directed_outline` accepted arbitrary casts. | Route approved profiles by subject; require two or three references for new seasons. `automation_runner.py` sends finale status into SEO instead of implying a sequel. |
| P1 | `seo_package.py:chapter_starts` silently dropped out-of-range markers. `seo_performance.py:analyze` lacked opening retention. | Reject impossible times, use matched measured opening retention in script and packaging hints. Export/import only; no extra OAuth. |
| P1 | `.github/workflows/generate_video.yml` offline fixtures printed staging success text. | Prefix test output and isolate runner files; trust only the real validation step. |
| Open | `reference_research.py:fetch_pages` uses MediaWiki extracts, not independent primary publishers. | Two pages do not establish corroboration. Hold sensitive, disputed or current claims without sufficient evidence. Add vetted primary-source retrieval before expanding scope. |
| Open | `visual_engine.py:fetch_scene_videos` ranks stock by search metadata. | Matching words and distinct hashes do not prove relevance, ownership, face continuity or distinct compositions. Reject unrelated actors and unclear rights on playback. No new character animation system. |
| Open | `production_budget.py:action_plan` limits staging to one admitted attempt per SHA per Pacific day. | Verify current unbilled balances first. No forced retries, key changes, ledger resets or bypasses. Provider deadlines, Meta URL ingestion, token validity, YouTube visibility and human acceptance remain unproven. |

## Evidence and acceptance

147 offline tests passed in a fresh Python 3.12 environment. `test_readiness.py`
exercises a failed live authorization, isolated partial dry preparation, sidecar
tampering, voice silence, subtitle mismatch, provenance, dry publication denial
and daily A/B/A/B across restarts. `test_render_contracts.py` checks duplicate
options and voice selection; `test_seo.py` checks timing and measured feedback.
The 48-hour, partial receipt and quota tests remain in the suite. All three
workflows passed actionlint (ShellCheck excluded); pip and diff checks passed.

Isolated `prepare` + `pack` ran on temporary synthetic MP4s with mocked
generation, model verdicts and search. Real FFmpeg mastering, cover handling,
decode, stream checks, mono proxies, SRT timing, manifest and hash checks ran.
Reel 46.58 s / -15.00 LUFS; Short 36 s / -14.96; documentary 361 s / -14.95.
These test signals are neither creative samples nor staging proof. Local
staging credentials and verified quota observation were absent.

1. Keep live permission false. Verify `main`, project separation, remaining
   unbilled capacity and dry-run selection. Follow `ZERO_BUDGET.md`. Never
   interpret `[offline]`, a push check or a provider wait as acceptance.
2. Require `STAGING COMPLETE` for all enabled roles. Download every referenced
   artifact, including earlier windows. For each role compare `shasum -a 256`
   of MP4, SEO, review and both SRTs to `plan.json` and the review's video hash.
3. Watch the entire MP4 on phone and TV, muted first for the opening, then
   with sound. A fluent Tamil reviewer checks names, English pronunciation,
   natural pauses, music, missing or repeated words, readable captions and
   translation, especially at cuts and the final seconds. Record SHA, run,
   role, hash, device, timestamps, reviewer and pass/hold for each sample.
4. Short: time the hook, check every important claim against linked sources,
   verify all five beats and the answer. Reel: compare cast, location, voice,
   clue and handoff with the previous part; require a real resolution. Film:
   check sources, uncertainty, chapter starts, 30-45 second re-engagement,
   and that the conclusion answers the opening. For all: inspect rights,
   first frame, cover, titles, links, hashtags and spoiler risk.
5. Any veto keeps production disabled. After acceptance verify production
   capacity and account permissions separately. The next production job makes
   new media, not a promotion of these samples. Verify actual public visibility
   and receipts; never retry an uncertain upload. Repeat sampling after changes.

---

# Historical: quality-first zero-budget checkpoint

| ID | Severity | Finding at `47cc8a1` | Change and evidence | Remaining risk |
| --- | --- | --- | --- | --- |
| ZB-1 | High | Creative and final review routes inherited a Lite-first default without a blinded benchmark. | Creative-only route tests; Lite reserved for structured stages. | No equivalence benchmark or certified local replacement. |
| ZB-2 | High | Restart discarded worker counters; screenshot-based limits did not establish current capacity. | Project/key-bound observation, encrypted ledger, pre-call debits, expiring reservations, concurrent-worker and cancellation tests. | Manual verified observation; not live provider accounting. |
| ZB-3 | High | Production schedules could publish without a verified cloud render. | Production requires opt-in plus a same-commit staging marker; staging has separate credentials, state and attempt guard. | No controlled cloud validation has passed. |
| ZB-4 | High | A quota hold could switch voice/model. | One speech model per free delivery; data-driven RPM/TPM guards and hard holds tested. | No new perceptual listening or subtitle-sync approval. |

Baseline reproduced: 98 offline tests; GitHub run 49125749043 passed the
credential-name check only. A local regression test rendered two short fixture
shots with FFmpeg. Separately, an archived 57.1-second 1080x1920 H.264/AAC
master measured -15.36 LUFS / -2.50 dBTP on the stereo mix. Neither test is
evidence of a complete newly generated production video.

# Release audit: hold production sign-off

Baseline: `ff7d76e` **plus the pre-existing dirty worktree**, not `main` alone.
Before edits, the tracked binary diff and all untracked, nonignored files were
snapshotted under `temp/audit-MlB2ct/`. No production state, database, secret,
media file, Git history, schedule or platform receipt was migrated. All
database and encrypted-state write tests used disposable fixtures. This is an
audit pass by the same coding assistant, not external independent certification.

## Execution boundaries

Scheduled Actions restores the encrypted journal, chooses prepare or repair,
generates three distinct assets, freezes the bundle, stages the Reel and then
publishes from verified hashes. Documentary uses Gemini research, screenplay,
speech, ASR, FFmpeg and final audiovisual review. Fact Shorts use sourced
beats; Instagram uses a pending episode and advances the series on confirmed
publication. Both vertical formats share a MoviePy renderer. The resilience
manager gates repeatable operations; the journal, not a model, governs sends.
The alert runs in a separate Actions job. Optional storage is S3-compatible
staging or a signed Actions artifact. The local scheduler and legacy GCP Flask
service are separate entry points, **not** equivalent to scheduled delivery.

## Issue register and changes

| ID | Severity | Root cause, affected area and correction | Verification / residual risk |
|---|---|---|---|
| A01 | Critical | Both Dockerfiles copied the whole workspace; ignored Git files could enter images/build uploads. Added Docker and Cloud Build allowlists. | Built images; checked absence of `.env` and credentials. Previously built images were not inspected or revoked. |
| A02 | Critical | Legacy provisioning exposed generation/cleanup publicly and provisioned unnecessary admin permissions and a key. Changed `setup_gcp.sh` to private invocation, attached identity, bucket-scoped object access and explicit scheduler invocation permission. Repaired build config and shell argument construction. | Shell syntax and local image build passed. Existing IAM, previous keys, bucket lifecycle and deployed services need an operator review; no cloud settings changed. |
| A03 | High | Images used Python 3.10, incompatible with current Gemini requirement. Updated images to 3.12. Compose passes optional environment configuration and retains state. | Both built; scheduler started/stopped, Gunicorn returned HTTP 200 and handled TERM. Compose config validated. Optional env-file syntax requires modern Compose. |
| A04 | High | Cloud-only pins had published advisories; two old Google clients constrained protobuf to an affected line. Updated affected requirements, removed unused scheduler SDK pin (provisioner uses `gcloud`). | Clean cloud installation, `pip check`, Flask smoke, resolved dependency scan. No container OS advisory scan. |
| A05 | High | Status-only SQLite updates erased platform IDs. Age-only cleanup trusted arbitrary stored paths and included unconfirmed/shared assets. Preserve IDs/timestamps; require positive retention and a confirmed unshared file in an output directory. Validate cloud cleanup input before storage access; propagate storage cleanup failure. | Isolated SQLite restart, cleanup fixture and Flask invalid-retention checks. No migration or real cleanup. |
| A06 | High | Raw Reel staging keyed only on MP4 existence; partial generation could leave an unapproved file. Use the same role/hash/scorecard gate as publication before staging. | Hash mismatch and three-role handoff tests; no hosted upload. Existing historical bundles retain their previous quality contract. |
| A07 | High | Local resource exhaustion could trigger another provider request. Treat memory/ENOMEM like disk exhaustion, not a provider outage. Bound the story SDK's internal retries/timeouts. | Memory/disk injection, lease contention and state-store failure tests. Not a real kernel OOM kill. |
| A08 | High | Legacy TTS skipped failed segments; local generation could report success after an unconfirmed Short or exit zero on failure. Fail incomplete audio and propagate failed generation status. Legacy GCP paths now distinguish unconfirmed upload from storage-only output. | Missing-segment test; missing-source container CLI exited 1. Legacy direct publishing still lacks scheduled delivery's durable receipt protection. |
| A09 | High | Final encoding checks accepted wrong video codecs, very low FPS and nonfinite audio durations. Explainer replay incorrectly inherited a story's 75-second ceiling. Check H.264, frame rate, sync and format-specific duration. | Negative encoding fixtures, 95-second explainer distinction, and real archived file inspection. These are not perceptual approval. |
| A10 | Medium | Alerts lacked incident context; recovered fallback openings could be invisible. Preserve existing transports/templates; add release, UTC report time, circuit and receipt context when available, aggregate circuit openings per run and retain redacted notification-job outcome artifacts. Remove raw exception text from several upload and HTTP diagnostics. | Mocked SMTP and HTTPS, stable HTTPS idempotency key, no resend on uncertain acceptance, allowlisted context, warning suppression for single retries. No inbox confirmation. |

## Verification matrix

| Result | Check | Observed evidence |
|---|---|---|
| PASSED | Frozen baseline and final offline suite | 76 before edits; **85 after**, using clean Python 3.12. Detailed named results: `temp/audit-MlB2ct/final-regression.log`. Includes real FFmpeg rendering/probing plus mocked provider failures. |
| PASSED | Restart and concurrency | Local bare Git origin, encrypted journal commit, fresh clone, decrypt into a fresh state directory: uncertain receipt preserved. Four simultaneous worker threads obtained exactly one half-open lease. Expired lease could not undo a later failure. Not a multi-host test. |
| PASSED | Fault isolation | Fixture HTTP 429/Retry-After, HTTP 500, invalid credentials, both providers unavailable, invalid output, bad state, failed checkpoint, memory/disk errors. Eligible fallbacks used or operation suspended. |
| PASSED | Three-role delivery integration | Distinct reviewed long/Short/Reel fixture hashes. Reel ingestion failed, other two receipts survived; rerun published only missing Reel. Separate uncertain-`media_publish` test did not resend. No fixture was a real social post. |
| PASSED | Media regressions | Source-linked research, unsupported claims, episode identity/continuity, subtitle mismatch, bilingual glyphs, missing/corrupt clips, stereo mixing and actual FFmpeg stream/timing tests. Side B 57.1-second master measured -15.36 LUFS / -2.50 dBTP. |
| FAILED | Two archived outputs vs current delivery gates | 392.57-second documentary failed the stereo gate. 31.03-second Short failed duration and stereo gates. Both left untouched. This is correct rejection, not evidence that a fresh full production succeeds. |
| PASSED | Build, static checks and dependencies | 56 Python modules parsed; Ruff critical syntax/undefined-name checks, actionlint, shell syntax, Compose config and diff checks passed. Clean base and cloud `pip check`; resolved scans: 66 base and 86 cloud packages, no skipped packages or known advisories. npm audit: zero reported. Narrow secret-signature scan: no matches in 109 tracked/pending files at scan time. Not a full history or type/security certification. |
| FAILED then PASSED | Docker builds | Initial container pip downloads failed TLS verification. Rebuilt with an optional, temporary build-secret CA bundle; did not disable TLS. Network-isolated app status, worker startup/shutdown, Flask health and invalid request checks passed. |
| BLOCKED | Full provider-backed Instagram/Short/documentary acceptance | No isolated cloud staging namespace, live reviewer evidence or test platform destinations used. No public uploads, mail submissions, or paid generation were performed. All three complete live pipelines remain **unverified**. |
| BLOCKED | Durable queue, DLQ, outbox and cost/queue monitoring | Not implemented in this branch. SQLite here is legacy metadata, not the distributed queue. No broker/migration to validate; do not represent journal tests as queue tests. |
| NOT TESTED | Live SMTP/Resend, real token scopes, GCP deployment/IAM, machine loss mid-render, production load and hardware listening | A mocked transport success, local HTTP 200, or cached media is not evidence for these boundaries. |

## Notification guarantees and limits

The existing `ALERT_GMAIL_ADDRESS` remains the recipient; no secret values
were read for this audit and no address was changed. Gmail uses TLS 465 or
verified STARTTLS 587 before authentication. HTTPS uses the configured Resend
sender and idempotency key. The worker does not wait for delivery. The alert
job records its outcome separately; uncertain acceptance is not blindly retried.
Missing context during runner setup produces a generic alert and log link.
`WARNING` is aggregated per successful production attempt with a circuit
incident; failed production attempts use `ERROR` or `CRITICAL`. Dry runs and
ordinary individual retries do not send mail. There is **no durable automatic
mail replay service**, guaranteed inbox delivery, DLQ threshold alert or
proof of all 15 requested scenarios end-to-end.

## Release decision

**Do not certify or deploy this as a queue-backed, end-to-end validated
platform.** Next gate: use an isolated state branch/repository, a test inbox
and test destinations. Generate all three roles, review the exact final files,
interrupt after checkpoint and after a simulated lost publishing response,
and reconcile without reposting. Test notification transport there. Restore
pending artifacts before deploying changes; the current 14-day artifact
retention is shorter than an indefinite provider outage. Do not enable the
legacy scheduler or Cloud Run publisher alongside Actions for the same account.
No software rollback requires schema changes. Keep the snapshot and the
pre-existing local changes; do not reset the worktree to `ff7d76e`.
