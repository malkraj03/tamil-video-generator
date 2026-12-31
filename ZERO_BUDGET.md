# Quality-first operation

The scheduled and manually dispatched Actions delivery path is in scope. Legacy
Cloud Run deployments are not controlled by an Actions flag. Do not deploy
those services or link billing. No local inference server is required by CI.

## Production schedule

Set repository variables under Settings > Secrets and variables > Actions >
Variables. One daily **15:30 Asia/Kolkata** trigger checks the encrypted
production deadline. It does not guarantee a public release at that exact time.

```properties
PRODUCTION_PHASE=PHASE_1
ENABLE_INSTAGRAM_REELS=true
ENABLE_YOUTUBE_SHORTS=true
ENABLE_YOUTUBE_LONG_VIDEO=false
ENABLE_AUTONOMOUS_CONTENT_DISCOVERY=true
ENABLE_AUTONOMOUS_PRODUCTION=true
ENABLE_AUTONOMOUS_QUALITY_REVIEW=true
ENABLE_AUTONOMOUS_SEO=true
ENABLE_AUTONOMOUS_PUBLISHING=true
```

| Explicit phase | Schedule |
| --- | --- |
| `PHASE_1` (default) | At least 48 hours between production starts. One Reel and one Short per completed cycle; no extra buffer renders. |
| `PHASE_2` | Daily at 15:30 IST. Enable manually after validating capacity and quality. |
| `PHASE_3` | Daily calendar, retained for compatibility with the legacy documentary switch. |

Change just one format variable to `true` or `false` for the next run. No
code push or phase change is required. Explicit `ENABLE_YOUTUBE_LONG_VIDEO`
overrides even `CONTENT_MODE=SHORT_FORM_ONLY`. If both types are eligible,
short-form and documentary slots alternate at the existing cadence. A single
enabled type repeats. With all three off, no production slot is claimed.
Disabling a format does not cancel a running job or remove published posts.
Queued videos and uncertain receipts stay with their respective platforms.

`ENABLE_VALIDATED_PRODUCTION=true` is the global live-run permission, not a
format selector. Keep it false during initial validation. A dry run never
publishes. Stage any newly enabled format missing approval on the current
revision; already approved formats do not need another render for that SHA.

There is no automatic promotion. A phase change cannot shorten an already
recorded deadline. The first production claim establishes the cadence; a
legacy journal with just `last_daily_slot` uses 15:30 IST on that date.
For example, a January 31 start at 15:36 IST permits the next start no
earlier than February 2 at 15:36 IST. The daily check tolerates up to 15
minutes of early runner jitter, waiting for the actual deadline before
claiming. Larger delays defer work to the next eligible trigger. No catch-up
batch is created.

The read-only check precedes rendering dependencies, provider admission and
generation. Off-days skip production, TTS, staging renders and publication;
the scheduled email may still report the next deadline. Production dispatches
and reruns share the same lock. A dry run does not advance the production clock.
`last_production_execution`, `next_eligible_execution`, `cycle`, `last_completed`
and `publication_log` live in the encrypted delivery journal. The quota ledger
retains individual worker debits; cycle reports record usage per execution.

The workflow fixes `COST_MODE=ZERO_BUDGET`, `FREE_TIER_ONLY=true` and paid
switches to false. Disabling discovery, production, review or SEO stops new
generation, never skips a gate. Publishing can be paused separately. The
older `ENABLE_SHORTS_REELS` and `ENABLE_YOUTUBE_LONG` are fallbacks only if
the corresponding individual flags are unset. Only the legacy long flag
requires `PHASE_3` and mixed mode (inferred if `CONTENT_MODE` is unset).
The legacy local runner is not the Actions queue worker. Do not run both.

### Reactivate documentaries

1. Pause `ENABLE_VALIDATED_PRODUCTION`. Check the encrypted journal's
   `paused_jobs` and archive needed work before GitHub artifact expiry.
   `PAUSED_BY_FEATURE_FLAG` preserves the original cycle, checkpoint and
   upload receipts, **not** an extension of GitHub's 14-day retention.
2. Set `ENABLE_YOUTUBE_LONG_VIDEO=true`. Leave phase and mode unchanged.
   Leave the vertical flags enabled to alternate short-form and documentary slots.
3. Supply a fresh staging observation, dispatch dry runs on the same revision
   until the missing formats pass, and inspect the actual exports. A
   Shorts/Reels-only approval cannot authorize a documentary.
4. After review, supply a production observation and enable validated
   production. The worker checks the staged formats, TTS configuration,
   provider holds and available quota before scheduling the documentary.
   Eligible paused work takes priority. Missing required artifacts or uncertain
   uploads require operator reconciliation; never erase receipts to retry.

## Before a controlled run

For Reel staging, a one-second synthetic `probe-*.mp4` checks the GitHub
artifact redirect and anonymous MP4 prefix before Gemini admission. It is
not a release or proof of Meta acceptance. The Third Bell pilot uses six
original procedural clue animations when its scene queries match; other
episodes and Shorts still need suitable licensed motion sources. Inspect
the actual narration, picture and timing in the approved delivery artifact.

Run the current `main` revision with **Generate and validate without publishing**
checked. The offline suite includes a real motion and Tamil caption composition
test. Before staging admission, the runner checks the project and fingerprint
against the observation and existing ledger, the pending story identity, voice
configuration and presence of a footage source. This does not confirm that a
provider is online or that each shot is available. Configuration failures here
do not spend the daily staging attempt. Do not reset the ledger on mismatch.

For an optional retention experiment, supply the `seo_performance.py` snapshot
JSON (`current` and `history`) as the `PERFORMANCE_SNAPSHOT` repository secret.
Use content types `Short`, `episodic Reel` or `documentary` with the production
category (series theme for Reels). Only fixed suggestions derived from at least
three distinct comparable peers over a matching window of seven days or more
enter a new script prompt. No raw analytics, media IDs or supplied instructions
go into the prompt. Data collection is not automatic. Omit for a cold start.

Keep `ENABLE_VALIDATED_PRODUCTION` unset. Use a dedicated **unbilled staging
project**, not a second key on the production project. Block billable Actions
overages and storage; use standard included runners. Set `STAGING_GEMINI_API_KEY`
as an Actions secret. Never paste the key into a workflow variable or a log.
The staging worker persists a separate encrypted campaign/usage ledger,
provider health and validation proof. It never advances the public episode
cursor. See `RESILIENCE.md` for recovery semantics and bounds.

### Private checkpoint storage

The default remains encrypted Git snapshots for existing installations. To
keep newly generated ciphertext out of Git, configure **before dispatch**:

1. Create a dedicated, unbilled Supabase Free project with no paid overages.
   Create a **private** Storage bucket named `automation-state`. Do not enable
   public access or automatic object expiration. Supabase S3 access keys have
   full storage access across the project, so never share this project with
   other data. See [S3 configuration](https://supabase.com/docs/guides/storage/s3/authentication).
2. Add a repository Actions **secret** named `CHECKPOINT_STORAGE` containing
   the JSON below, with actual values from Storage > S3 Configuration. The
   plan and privacy fields are operator attestations, not live billing checks.
   Leave the existing encryption key and its fallback unchanged.

```json
{
  "plan": "free",
  "private_bucket": true,
  "dedicated_project": true,
  "project_ref": "<20-character project ref, not a URL>",
  "region": "<S3 region>",
  "access_key_id": "<S3 access key ID>",
  "secret_access_key": "<S3 secret access key>"
}
```

3. Run a dry run first. Each save encrypts locally, uploads under a new
   content-addressed key, reads back and verifies the ciphertext, then pushes
   a reference to `automation-state`. Only the confirmed Git head is current.
   Unchanged legacy snapshots still decrypt locally. Restore, deadline checks,
   controls and scheduled recovery all understand both formats. Verify a
   subsequent fresh worker restores successfully before enabling production.
4. Once references exist, keep the project, bucket and secret available.
   Removing the secret or reverting to an older reader is **not** a rollback.
   Back up the bucket and branch together. Monitor free storage and egress;
   snapshots accumulate, including orphan uploads from interrupted pushes.
   There is no automatic cleanup. Never expire an object referenced by a
   current head or required recovery point. Stop automation before free limits.

For `GH013` or `CHECKPOINT_UNCONFIRMED`, review the first checkpoint error,
not the downstream reservation cleanup. Keep push protection enabled. Do not
force-push, clear reservations, or trust the failed worker's local retry time.
Use a fresh worker to restore the confirmed head and respect its lease.
An existing campaign on the same revision requires `resume_staging=true`;
a new revision requires a new campaign and a newly reviewed pilot fingerprint.

For the unpublished Third Bell pilot and standalone Shorts, staging resolves
`auto` to Gemini Charon. `INSTAGRAM_GEMINI_TTS_VOICE` (pilot) and
`GEMINI_TTS_VOICE` (Shorts) can explicitly pin Charon or Sulafat. Continuing
seasons retain their casting. Keep the settings unchanged when resuming.
Listen to the staged Tamil performance before authorizing the exact artifacts;
the local voice auditions are not used by Actions.

With the default one-request headroom, admitting both fresh vertical formats
in one window requires at least 17 Flash, 23 Flash Lite and 7 TTS requests
remaining, before other reservations and provider holds. Enter the observed
balances, not these thresholds. A smaller balance can admit just one format.

Set `STAGING_GEMINI_PROJECT_ID` and `PRODUCTION_GEMINI_PROJECT_ID` to the
respective verified project IDs. Set `STAGING_QUOTA_OBSERVATION` (and later `PRODUCTION_QUOTA_OBSERVATION`)
as JSON repository variables. An operator or trusted monitoring integration
must supply real values from the project. The following is a **deliberately
invalid template**. Repeat the model object for each of the three models.
Alternatively run `python3 scripts/quota_observation.py staging` in a local
terminal for a guided form (`production` for the production project). It
has no network access and outputs the JSON variable, never the key.
`remaining` is a conservative remaining daily request count, **not peak use**.
`max_input_tokens` bounds a single input, including multimodal media; reserve
a conservative upper bound, not an average. Times must include a UTC offset.

```json
{
  "environment": "staging",
  "project_id": null,
  "source": "Google AI Studio",
  "billing": "unbilled",
  "dedicated_project": true,
  "no_paid_overages": true,
  "verified_at": null,
  "key_sha256": null,
  "models": {
    "gemini-3.8-flash": {"free": true, "rpm": null, "rpd": null, "tpm": null, "remaining": null, "max_input_tokens": null},
    "gemini-3.5-flash-lite": {},
    "gemini-3.8-flash-tts": {}
  }
}
```

Use the SHA-256 of the exact UTF-8 key bytes without a trailing newline.
This binds an observation to a key; it is **not** independent billing
verification. Check [active limits](https://aistudio.google.com/rate-limit)
and [Google's definitions](https://ai.google.dev/gemini-api/docs/rate-limits).
If today's usage or unbilled status is unknown, leave the observation unset.
Refresh after each midnight Pacific; no automatic assumption of a full refill.
Updating remaining capacity within a day conservatively also subtracts the
worker's recorded use. Shared use outside this worker invalidates the forecast.

The production planner claims one eligible IST invocation under Actions concurrency.
It repeats A (Reel + separate Short, 16/22/6) by default. B (one documentary,
10/18/10) uses no quota while disabled. A date change never consumes a queued
asset. Pending legacy releases retain their original transaction boundaries.
Reservations estimate calls, not
confirmed provider consumption. Model columns below: creative Flash,
structured Lite, approved expressive TTS. Budgets are **planning estimates**.

| Format | Flash | Lite | TTS |
| --- | ---: | ---: | ---: |
| Reel | 7 | 10 | 3 |
| Short | 9 | 12 | 3 |
| Documentary | 10 | 18 | 10 |
| Staging total across quota windows (not a single reservation) | 26 | 40 | 16 |

`TTS_RECOVERY_HEADROOM` and `LLM_RECOVERY_HEADROOM` (default/minimum 1 per
model) are held out of the daily balance. Admission subtracts existing use
and live reservations. The individual capacity estimates are not additive.
Staged Reels may reserve up to six additional Lite calls for caption recovery
only from surplus after base reservations and headroom. This covers two extra
full-clip plus split recognition rounds. The 16-call Reel Lite ceiling is shared
across workers in the same campaign and Pacific day, not renewed on resume.
With local Shorts discovery enabled, a staging worker can reserve 7 or 8
Flash calls for Shorts when 9 do not fit after headroom. Seven covers a
script, one correction, review, one revision and recheck, AV and SEO. This
does not waive any checks or guarantee completion if a provider fails.
The daily limits are unchanged. `RESERVATION_HOLD` diagnostics distinguish
exhaustion from an expired lease, missing job or identity mismatch.
Day B may reserve a smaller positive speech tranche; no partial film is
published. On a normal quota stop, a separate 14-day artifact carries the
approved draft, hash-named source media, pinned voice/model and synthesized
chapters. The encrypted journal records the artifact only after successful
upload. An unavailable required artifact stops recovery. A hard runner loss
before artifact upload can lose work since the last checkpoint. Completed
final exports and platform receipts remain separate from work artifacts.

The campaign workflow promotes exact staged artifacts instead of generating
new inventory at publication time. Reconcile legacy pending queues, paused
jobs and uncertain uploads before enabling promotion. The legacy inventory
builder and refill targets are not authorization to publish different files.
Disable billable Actions overages before bootstrapping. Do not let the queue
sit beyond the artifact retention window.

The encrypted journal records pending drafts, approved future handoffs,
approved portrait frames when designated, artifact pointers and receipts.
Only a confirmed Instagram media ID advances the public series state.
Stock motion clips must be distinct with recorded sources and licensing;
this is not a generative actor system or proof of copyright clearance.
Short covers and suggested pinned comments are packaged for editorial use;
the uploader does not automatically pin comments or set a Shorts thumbnail.
Three review failures hold that destination for operator review. A provider
hold (`WAITING_FOR_PROVIDER`) does not count as a rejected draft. Editorial
Flash calls allow up to 300 seconds per attempt and one transient retry.
For transient Gemini failures, an eligible retry waits 60-90 seconds, then
120-180 seconds if a third attempt is allowed. If `Retry-After` opens
the circuit, the worker can wait up to 10 minutes for the existing
cooldown and recheck probe eligibility within the same attempt budget.
Failed attempts still consume quota. A waiting run is not staging approval.
Reconcile uncertain uploads with the platform before any manual recovery;
do not reset receipts. Current-day observation and same-revision staging
approval rules still apply. Independent frozen-asset publication does not
require a fresh **generation** allowance.

Default staging attempts both but can reserve just one when capacity is
limited; it finishes when both are approved. With documentaries enabled, a new
Pacific quota day can then admit the documentary (10/18 plus a positive
speech tranche after headroom). Documentary-only staging starts with B.
Approved formats are tied to the SHA, stage worker, artifact and media hash.
An incomplete documentary resumes from its staging-only work artifact.
Do not lower estimates, change the voice or rotate keys to force admission.
Retryable starts and pronunciation pickups also consume reservations; failed
requests are never refunded. A crash leaves the balance conservative until
lease expiry. The Actions concurrency group and non-force encrypted Git push
protect this repository's worker; this is not a cross-repository quota broker.

Staged stories restore narration and pickups from the campaign's verified
audio artifacts, not the shared WAV cache. The encrypted ledger also saves
first-pass timing evidence, pause-delimited recognition spans and aligned
drafts separately. Evidence may contain mismatches and is never approval:
reassemble and verify every word before translation, validate final cues and
apply any configured independent veto. Long disputed passages can use up to
three shorter recognition calls when real pauses permit. All calls count
against the existing reservation. Staging Flash creative requests default to
300 seconds per attempt, with at most two attempts and no hidden SDK retries.
After a transient `text` failure, the second staging Flash attempt uses
streaming and `LOW` thinking to reduce the wait for the first response.
It keeps the same model, prompt, schema, validators and quota charges.
Only a complete stream ending in `STOP` can reach validation. A dropped
stream is a provider failure, not a usable draft or a third attempt.
This cannot restore service during a persistent provider outage.
A final transient failure opens the stage/model circuit so the other format
waits rather than spending its allowance immediately on the same route.
For staging Flash, repeated HTTP 408, 500, 502, 503, 504 and transport
failures default to an 8-minute backoff plus up to 96 seconds of jitter
instead of doubling into hours. This does not change 429 or billing holds.
An existing deadline, explicit operator cooldown or maximum, and longer
provider `Retry-After` still apply. A 503 during an exclusive Flash recovery
probe reopens the circuit without a second same-worker attempt on that request.
For other transient probe failures, the worker can wait for a new exclusive probe within
the same two attempts, provided its reservation and lease allow time for
the delay, minute limiter and full request deadline.
Each call is charged. By default Flash remains the only editorial reviewer.
The staging-only scorecard exception below replaces the second Flash attempt,
not an additional request.
During a verified transient text hold, Shorts can start from an unused local
question, not a local answer. Source retrieval, evidence selection and
creative approval remain mandatory. If every pending format needs the held
text route, a fresh or resumed staging worker can wait up to 15 minutes
before admission, without claiming a campaign lease or reserving requests.
It rechecks the observation, controls and campaign before proceeding.
It does not wait across the Pacific reset, override a lease or probe early.
The scheduled recovery check also rejects incomplete quota observations.

For an isolated story ending mismatch, the one pronunciation pickup can
replace just the remaining sentences. The original must have a matching
prefix through a complete sentence, a confirmed pause in the source WAV,
and at most 12 seconds left to replace. Otherwise the pickup covers the
whole chapter. The joined WAV is checkpointed as the pickup and must pass
full speech and subtitle validation; no previous cue is approval of the join.

Dispatch on main with dry run checked, **only after verification**. Start
once, then use `resume_staging=true` with dry run still checked on the same
SHA. Stop after `STAGING COMPLETE`. Check every artifact, factual support,
Tamil/English narration, subtitle sync, mix, continuity and the job summary.
Only after human acceptance, set `AUTHORIZED_STAGING_PROOF` to the exact
`proof` digest in the summary. Production also requires explicit
`ENABLE_VALIDATED_PRODUCTION=true`, `ENABLE_AUTONOMOUS_PUBLISHING=true`,
a fresh independent production observation and credentials, unchanged
formats, a due slot and matching encrypted proof. These flags can enable
scheduled publication; leaving them disabled is the safe default.
Neither a green push check nor the recovery check grants approval.

## Automatic recovery

Story recognition uses the isolated 24 kHz mono WAV, not the music mix or an
MP3 transcode. On a mismatch, pauses can isolate a disputed phrase. Matching
prefix and suffix cues keep their original timestamps only when no cue crosses
the chosen pause. Ambiguous boundaries require both sides to be recognized
again. The complete merged recording
must still match the approved narration after conservative normalization;
similarity is diagnostic only. The recognizer never receives the script.
Each pronunciation pickup has its own audio-bound validation checkpoint.
Without a safe pause, a staged story can retry recognition once for a pure
word-boundary disagreement. The script is never sent to the recognizer and
the complete result must match. Only in fiction, `மட்டும் தனியா இருந்தது`
and `மட்டும் தனியாக இருந்தது` compare alike; the recorded cues are preserved.
New staged vertical speech requires capacity for both final Flash reviews.
A failed TTS request is not automatically repeated in the same synthesis
call; valid takes and verified caption work are restored on resume.
`FULL_CLIP_MISMATCH` in staging diagnostics describes the first pass, not
necessarily a failed take; `TRANSCRIPT_MISMATCH` reports a rejected take.
Missing, malformed or incomplete caption timing is not proof of a bad take.
These responses can trigger a bounded recognition retry on the same audio.
If still unusable, staged recordings wait for provider recovery within the
existing campaign limits. A worker may restore saved speech after its last
voice debit for this check; it cannot synthesize without reserved capacity.
Actual transcript mismatches still require a verified pickup or rejection.
If the recorded words and timing match but an English caption is missing or
contains Tamil script, only the affected text is sent for translation. Phrases
over eight words are paginated within their measured time span, with approximate
internal boundaries, and translated by page. These requests use the existing
Lite reservation. `CAPTION_REPAIR` records the counts. No draft can enter the
caption cache until the final bilingual cues pass validation.

Staging checkpoints the declined first Shorts lead, fallback subject, retrieved
pages and question responses separately. After a provider outage a resumable
campaign can reuse those steps, but still requires independent evidence selection.
A terminal staging rejection prevents promotion and retry of that campaign;
remaining formats are deferred rather than spending more quota. Transient
holds still allow sibling work. Only waiting or partial campaigns have a retry deadline.

Shorts correct planned timing and hook metadata before editorial review. A
malformed plan gets one targeted rewrite on the same evidence before switching
leads. FFmpeg can adjust a near-miss spoken hook by up to 8% in tempo without
cutting words. The measured 1-2 second gate and caption checks still apply.

Vertical editorial review allows up to two copy revisions, with a fresh verdict
on each changed draft. Each revision requires at least four remaining creative
calls: rewrite, recheck, final video review and SEO review. Provider retries
consume the same reservation. A veto never becomes an approval on timeout.

If email submission fails, check the Actions run summary and notification
artifact. An email failure no longer changes the delivery result. A successful
job alone is not a publication receipt; check the platform IDs in the journal.

## Benchmark and acceptance

For local creative work during an outage, use an installed Ollama GGUF model
on `127.0.0.1:11434`. Use the exact tag from `ollama list`. The audition
does not download models, use Gemini, or call a publishing API. Example:

```bash
source .venv/bin/activate
python creative_audition.py qwen3:8b trial-01
python creative_audition.py qwen3:8b storyboard-01 --case shots
python creative_audition.py qwen3:8b draft-01 --brief brief.txt
python creative_audition.py qwen3:8b comparison-01 --case facts --reference reference.txt
```

Each run needs a new name. Look under `temp/creative-auditions/<run>/`.
For `--case shots`, inspect `shot-draft.json`: proposed English direction
is paired with the unchanged six pilot lines, not applied to the renderer.
The default run writes four drafts and four editorial scorecards. The
editorial cases use the actual review prompt and score schema. Compare
`pilot` with `broken_handoff` (Ravi is the uncle, not the father; Meena
must keep the knot tied), and `moon` with `false_moon` (the Moon rotates).
Check the specific reasoning in the fixes and unsupported claims, not just
the scores. A count of Tamil words is not a language quality verdict.
The reference for a blind comparison must use the identical `*-brief.txt`
prompt. Share only `blind/A.txt`, `blind/B.txt` and `blind/judge.json`.
Trial reports pin the local model digest, never qualify a route and cannot
produce a staging proof. Hosted Actions runners cannot access your Mac's
loopback service. Do not expose it to the internet.

### Optional runner-side Shorts topic selection

`ENABLE_OLLAMA_SHORT_LEADS` defaults to false. For a **new** staging campaign
only, set the repository variable to `true` before admission and keep it fixed
for resumes. This is a selection experiment, not an alternative release judge.
For an admitted evergreen Short with two unused repository questions, the
Linux worker downloads a checksum-pinned Ollama binary and runs the pinned
Qwen 3 8B GGUF locally on CPU with cloud inference disabled. No Ollama API key,
Mac tunnel or paid GPU is needed. Allow about 6.5 GB of download, 9 GiB of free
disk and up to 8 minutes of additional runner time. Use only with free Actions
capacity and paid overages blocked. No model cache is shared across workers.

The model scores two questions separately for visual motion, familiarity
and simplicity. A second pass in reverse order must agree on the winner.
Only the chosen index is used, never generated claims.
Ties, unavailable runners and malformed scores use an unused curated research
question instead of spending Flash on topic discovery. Both question banks
are checked against history, and the category order is frozen across resumes.
The second research attempt can also use a fresh curated question without a
second ranking run. Metered discovery remains available when questions run out.
`OLLAMA_LEAD_SELECTED` or `OLLAMA_LEAD_ABSTAINED` appear in staging diagnostics
when attempted. The selection is checkpointed. Retrieval, evidence selection,
script generation, editorial review, speech checks, audiovisual review and
SEO remain mandatory. Production promotes the approved artifact unchanged;
there is no model invocation during publishing. Qualify the resulting topics
and videos in staging before authorizing the exact proof.

### Optional reviewed pilot handoff

Leave both settings below unset for normal staging. This option supplies
only the six pilot camera directions to editorial and final export review.
It does not generate new animation rigs, replace the locked Tamil dialogue,
or authorize a release. It does not remove the Flash review requirement.

1. Generate a `--case shots` draft. Check each action against the animation,
   correct the `proposed_direction` fields as needed, and retain the original
   file separately. Do not change scene numbers, narration or model identity.
2. On the exact committed revision to be staged, run
   `python pilot_handoff.py temp/creative-auditions/storyboard-01/shot-draft.json`
   with the path to your corrected file. Review every printed line.
3. Only if accepted, place that JSON in the Actions secret `STAGING_PILOT_DRAFT`
   and its displayed fingerprint in the Actions variable `REVIEWED_PILOT_SHA256`.
   The fingerprint identifies content and revision; it is not a signature.
4. Start a fresh dry run for the unpublished Third Bell pilot. Neither
   production nor later episodes import drafts. Keep both settings unchanged
   for resumes. Remove both for other revisions or a different episode.
   A mismatched file, revision or missing setting blocks preflight.

### Optional staging scorecard comparison

Only the Instagram and Shorts **scorecard** can use a second reviewer. Do
not set `REVIEWED_EDITORIAL_BENCHMARK` without a real independent review.
The offline tool prepares prompts or checks evidence; it never calls an API,
changes GitHub settings, or approves content.

```bash
source .venv/bin/activate
python editorial_benchmark.py prepare temp/editorial-review-01
# Complete the comparison as described below, then:
python editorial_benchmark.py check temp/editorial-review-01
```

1. Use the four UTF-8 prompts and `schema.json` with each exact model named
   in `comparison.json`. Use approved, unbilled quota separate from the
   dedicated automation project or existing responses to the identical prompts.
   Keep the original JSON scorecards under their respective model keys.
2. Give an independent Tamil-English judge each prompt and randomly labelled
   pair without model names. Check all ten scores, specificity of fixes, the
   broken handoff and false lunar claim, and false alarms on the controls.
   Record the judge's observations in `judge_note` and set `accepted` to true
   only for a pair they accept. The operator attests to provenance and human
   review; the checker cannot authenticate the source of pasted responses.
3. `check` requires the current suite, complete cards, agreement at each
   8.5 cutoff, agreement on mandatory findings, and the targeted vetoes.
   After a pass, put the **complete comparison.json**, not its digest,
   in the Actions secret `REVIEWED_EDITORIAL_BENCHMARK` before the first
   staging dispatch on a new revision. Keep it unchanged on resumes.
   Absent, invalid or stale comparisons leave Flash as the only reviewer.
4. In an admitted dry run, a transient Flash failure or active transient
   hold can route the scorecard directly to Lite. This requires operator
   fallback controls, a healthy or probe-eligible route, and more than three
   reserved Lite calls. Each model gets at most one attempt in this mode.
   No route switch on a veto, malformed card, quota, billing or operator hold.
   The same schema, revision rules and threshold apply. Admission still checks
   Flash for writing; AV and SEO approval still require Flash. Check
   `editorial_attempts` and `deferred` in the campaign summary. A complete
   Flash outage can still block the release.

Creative writing, final audiovisual and final SEO review stay on the previous Flash
route. No alternative voice, local model or Lite creative writer has passed
acceptance. For each format, generate original samples against identical
briefs/evidence with the reference and candidate under a verified quota.
`python scripts/blind_benchmark.py reference.txt candidate.txt brief.txt NEW_DIR`
shuffles labels. Give a fluent Tamil-English judge only the brief, A/B texts
and judge form, not the private key. Record scene-specific observations, scores
and vetoes before unblinding. Repeat across horror, sentimental, factual and
documentary material. A factual or continuity veto fails regardless of average.
Audio candidates require separate blind listening and recorded-caption checks;
text scores alone cannot qualify a voice. No benchmark auto-enables a model.

Not yet validated: provider-backed quotas, all-format E2E, human voice parity,
project billing telemetry, provider-measured tokens, live buffer durability,
or cross-host operation outside Actions concurrency. Keep production held.
