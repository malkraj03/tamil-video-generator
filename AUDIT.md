# Quality-first zero-budget checkpoint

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
