# Cloud studio

## Cinematic 3D

New studio Shorts, standalone explainer Reels and documentaries use `cinematic.py`.
The main studio prioritizes construction solutions, agriculture, everyday products,
vehicle mechanisms and practical engineering. Reels use the evidence-backed
engineering profile; no fiction series state is advanced. The existing filename
`story-production.json` is retained for compatibility with frozen bundle tooling.

All three destinations use `STUDIO_POLICY.explainer_voice` (default `Charon`,
alternative `Sulafat`). These are slots in `voices`, not promises about the
underlying speaker. Map the selected slot to a qualified Tamil narrator. The
policy is frozen per cycle; do not swap it during recovery. A social video is
not a voice licence. Scheduled releases recheck the slot, the 90/100 editorial
minimum, and a non-cartoon 3D shot and footage record for every scene.

`wheel_review.py` is a separate, private camera-sampling test. In a provisioned
Apple Silicon checkout run `HF_HUB_OFFLINE=1 temp/maya-env/bin/python wheel_review.py voice`
then `.venv/bin/python wheel_review.py`. The synthetic Vasant read and the
hand-directed demonstration are not an approved cloud run. The model uses
eight evenly spaced spokes: 40 degrees clockwise per sample appears to move
five degrees backwards; 45 degrees returns the same unmarked pattern.

The writer translates each approved shot into a bounded JSON scene, not
executable code. The worker renders it with Three.js in Chromium at 30 fps
after speech alignment. The lighthouse is a dedicated procedural ocean,
tower and light rig. Other scenes use modeled parts, actor rigs and moving
cameras; the renderer cannot reconstruct arbitrary landmarks or faces.
Inspect recognizable objects, physical contact and continuity in the complete
AV review. Do not substitute the lighthouse for an unsupported scene.

Include `assets/beacon.frag`, `animation/cinematic.js` and `cinematic.py`
in the scheduled revision. The runtime image already installs the locked
Three.js and Chromium dependencies. Test both sandbox slots on the new
revision and check renderer time, writer quotas and storage before enabling
live delivery. The older stock/Gemini pipeline is separate.

The optional `eva` scene uses `orbit_motion.py` and ModernGL (tested with
5.13.0 on macOS; a Linux worker needs an EGL OpenGL 3.3 context). Install
and qualify the renderer in the worker image before expecting this scene
type in the cloud. Only named pairs of astronauts in Earth orbit are
eligible. The first approved red/blue suit assignment persists across
shots; a later swap is rejected. The texture adapts NASA AS17-148-22727
as an illustration, not mission footage. See `assets/SPACE.md`.

`orbit_story.py speak` and `orbit_film.py` are a private two-voice
audition, not a release path. Run the former in the offline Maya
environment and the latter in the render environment with ModernGL.
The film uses built-in Kayal and Siddhant personas, not the production
voice policy. Never promote the result on the strength of a technical
stream check alone.

Set `STUDIO_INSIGHTS=true` to use seven-day results on qualified live daily
runs. Supply `STUDIO_ANALYTICS_REFRESH_TOKEN` for YouTube Analytics and
`STUDIO_INSTAGRAM_INSIGHTS_TOKEN` for Instagram Insights in the protected
environment. Use read-only scopes, not upload grants. Compare
`audience-patterns.json` with `feedback.json` on the private volume. Category
experiments require four distinct uploads and four comparable peers, similar
runtime, sufficient reach/views, stronger like rate and sustained viewing
and sharing. Missing measurements do not count as zero. Reviewed descriptions
and tags live in each frozen SEO sidecar; confirmed copy is retained in the
journal's `content_history` under `published_copy`.

## Source-bound factual checks

The factual studio checks Tamil and English narration and overlays separately.
`factual_guard.py` extracts a limited set of objects, named entities, owner
and recipient roles, actions, dates, quantities, units, qualifiers, negation,
uncertainty and causal language. Recognized details must fit together in a
single clause of a cited note. A number in another note cannot support a
different subject or date. Ambiguous multi-measurement clauses and detected
conflicting records are held for revision. Uncited declarative copy is held
even if the reviewer returns `no_claim`.

Shorts use their existing shot citations. For documentaries the studio
stores the editor's source indices in `scene_citations` on the approval
receipt. The release check replays deterministic checks against those notes;
older documentary sheets without the bindings require fresh review. Do not
invent or backfill citations. Fiction is not treated as sourced reporting.

This is a veto layer, not independent web research. The bilingual vocabulary,
grammar, quantities and name handling are bounded; unknown relationships
can escape detection and legitimate paraphrases can be held. A match does
not prove the source trustworthy, the translation correct or the story
ready. The separate model review and production gates still apply.

For dates, measurements, actions, roles and causes, the local studio also
requires two matching, differently worded passages linked to disjoint HTTPS
hosts. It groups Wikipedia languages and NASA subdomains. This screens for
structural agreement, not publisher independence or source correctness.

Writing runs also test two pinned MIT-labelled ONNX models (MoritzLaurer
multilingual MiniLMv2 and mDeBERTa) on English premises and isolated Tamil
hypotheses. Each supported item must score at least 0.90 entailment and
each unsupported item at most 0.10. These are experimental thresholds, not
calibrated probabilities of truth. No candidate is used for production.
The separate semantic job does not authorize a fiction pilot.

## Independent editorial qualification

`Tamil editorial qualification` runs on changes to its own workflow,
`editorial_qualification.py` or its tests, or by dispatch. It uses the existing
public-repository `ENABLE_FREE_CREATIVE_TEST` opt-in. Three isolated CPU jobs
evaluate the pinned Apache-2.0 Q4_K_M snapshots of Mistral Nemo Instruct,
Mistral 7B Instruct v0.3 and [Qwen2.5-7B-Instruct](https://huggingface.co/bartowski/Qwen2.5-7B-Instruct-GGUF)
(about 16.5 GB total across runners). No writer, speech, rendering, storage
or platform credentials are needed. To run one job in the isolated studio
environment with llama-cpp-python 0.3.16 and huggingface-hub installed, set
`RUNNER_TEMP` and run `python editorial_qualification.py qwen25` (or `editor`,
`nemo`). The temporary model is removed when the job exits normally.

Each reviewer scores ten fixed Tamil contrast pairs across five paired
conditions: baseline, repeat, swapped passage positions, reformatted data
and reversed scoring order. Each passage is also scored alone, without its
counterpart. This yields 70 scoring requests per reviewer before the six
evidence controls. Reports normalize the numbers to
`[preferred, flawed]`. A pass requires every preferred score to meet the
studio threshold, every flawed score to fall below it, exact repeatability
and no ranking or decision reversals. The six separate evidence controls
must also have zero misses and false alarms; deterministic catches do not
earn the model credit. Separate storytelling, spoken-text and factual
diagnostics require all controls in that group to pass; factual diagnostics
also require independent evidence calibration. These groups never route
production work. A held reviewer fails its own job without cancelling
the others. Summaries contain scores and failure categories, not prose.

These are author-labelled regression checks, not a representative human
rating study, an audio test or approval for production. Even a perfect
result leaves routing unchanged and `release_eligible=false`.

## Hosted private pilot

`[sandbox] [no archive]` on a development push touching a benchmark path,
or dispatch mode `sandbox`, runs writing, speech and visuals in the same
workflow. Only a successful matrix, a passing ADA baseline and a matching
editor-reviewed pilot digest can admit the hosted pilot. No previous run's
review result is reused. All three voices get one slower pickup per held
line. Both recognizers must match exactly and all take checks must pass.
Pickups never overwrite the original qualification.

This is an integration test of the original scripted `first_season.pilot()`,
not a way to turn three-sentence writing exercises into finished films.
It uses the GitHub-hosted CPU and pinned public Hugging Face snapshots, no
Kubernetes, publication tokens or external inference. The
pilot digest binds this sandbox only; it is not `REVIEWED_PILOT_SHA256`
for a separate staging draft, or an artistic or commercial approval.

The worker verifies all 22 lines before rendering. It checkpoints accepted
audio in authenticated, revision- and line-bound records of at most 1 MiB
each. A killed or crashed inference process can restart once on the same
runner. A quality veto is never retried by the workflow. The disposable
runner holds the key; losing that runner requires a fresh rehearsal under
the no-archive policy. No checkpoints or MP4 leave it. The finished export
is technically inspected (including stereo and two mono playback checks)
and discarded, with no release or scheduling path.
The separate cluster deployment below is not a dependency of this test.

Only a dispatched sandbox on `autonomous-local-studio` with the separate
`ENABLE_PRIVATE_TAKE_RECOVERY=true` opt-in may use `CHECKPOINT_STORAGE`
and `SPEECH_TEST_KEY` from `speech-test`. This permits encrypted, verified
take reuse across runners at the exact same revision after fresh admission.
The dedicated take prefix is capped at 24 MiB within the 750 MiB bucket
budget. Ambiguous objects, truncated listings, corrupt tokens and storage
failures stop the rehearsal. No automatic deletion. Pushes, including
`[no archive]` runs, never receive those credentials in the pilot step.

## Three-account speech test

Use `Tamil speech integration test` to exercise the real speech and ASR
workers on three fixed Tamil fixtures (measurements and uncertainty, fiction
with negation, and code switching). No cluster, Docker registry, paid endpoint,
Gemini, social credentials, production state or laptop model cache is needed.
This is a bounded software integration test, not a recurring production
render farm. See [GitHub Actions terms](https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features#actions).

1. In the **public** GitHub repository, create the `speech-test` environment.
   Restrict it to the trusted `autonomous-local-studio` branch and protected
   default branch. Review changes before allowing either to access secrets.
   Configure these environment secrets, not plaintext variables:
   - `HF_TOKEN`: fine-grained read access to the approved
     `ai4bharat/indic-parler-tts` repository and public model downloads.
     No inference or write permission. A laptop login is not shared with CI.
   - `CHECKPOINT_STORAGE`: use the existing [Supabase configuration](ZERO_BUDGET.md)
     only if it is a dedicated, unbilled Free project with a private
     `automation-state` bucket. Supabase S3 credentials are project-wide;
     do not expose a project shared with unrelated data. Use a separate
     dedicated free test project if the existing credentials are live-only.
   - `SPEECH_TEST_KEY`: a unique random 32-byte or stronger secret. Keep a
     backup in a password manager, separate from production encryption keys.
2. Check the free plan and remaining storage/egress, then set the **repository**
   variable `ENABLE_FREE_SPEECH_TEST=true`. This does not change `STUDIO_MODE`,
   `CLOUD_PUBLISH`, or the existing delivery schedule. No PR or cron trigger.
   Before merge, enable it **before** pushing a relevant speech change to
   `autonomous-local-studio`. When the workflow exists on the default branch,
   it can also be dispatched from Actions. Disable the flag to stop new runs.
3. Standard public Linux CI downloads about 6.7 GB of pinned model files
   directly from the Hub per run after a disk check. The project keeps no
   weight cache or public audio artifacts. Speech synthesis and blind ASR run
   sequentially with offline model loading. Missing resources, access denial
   or timeout fail the run. Do not switch to paid runners or inference.
   Jaya and Kavitha each read the same three clips. A failed clip gets one
   clearer, slower retake without changing the script or speaker (12 takes
   maximum). Whisper checks all clips; Tamil-only CTC must also agree on
   the two Tamil clips and cannot adjudicate English. No majority vote.
4. Each completed voice gets an encrypted report (maximum 8 MiB each, 16 MiB
   total) uploaded to Supabase and read back for integrity. Public notices and
   summaries contain only speaker, case, take count, verdict codes and report
   digests. A held candidate fails the test even if another voice passes.
   The final take, private transcripts, cue times and attempt metrics are
   retained. Each completed attempt consumes storage, including
   mismatches. Track usage against [Supabase limits](https://supabase.com/pricing).
   No automatic deletion. A failed download or crashed model may leave no report.
5. To review audio privately in a trusted workspace with `requirements-studio.txt`
   installed, inject `CHECKPOINT_STORAGE` and set `STATE_ENCRYPTION_KEY` **for
   this process only** to the test key. Do not change the production key.
   With `SPEECH_TEST_KEY` injected into the shell and `DIGEST` from the summary:

   ```sh
   STATE_ENCRYPTION_KEY="$SPEECH_TEST_KEY" python speech_rehearsal.py restore "$DIGEST" temp/private-review
   ```

   Use a new directory under an existing private parent. The output is three
   WAVs and a JSON diagnostic report. Strict transcript or timing mismatches,
   silence and clipping hold the candidate. Even a perfect match is not proof
   of natural delivery, commercial rights or finished-video quality. No result
   can promote a model or publish a release.

## Independent creative and motion benchmarks

`Tamil creative and motion benchmarks` is a separate opt-in cloud integration
test. After checking the free runner allowance, set the repository variable
`ENABLE_FREE_CREATIVE_TEST=true` before pushing a matching development branch
change. No secrets or uploads are required unless private archival is enabled.
Each benchmark is capped at 45 minutes. A changed-path check selects writing,
speech or visual checks independently. Shared workflow/test changes run all
three component checks. Reel integration changes run the full motion job;
if the previous commit isn't available in the shallow checkout, the fallback
is writing plus full motion. Manual dispatch (when available on the default
branch) supports `speech`, `visual`, `writing`, `motion` and `full`. Only
`motion` and `full` include the complete Reel. Use `[no archive]` in the
push head commit to skip archival even when the repository opt-in is set.

- Speech: the same four normalized Tamil lines are synthesized once each by
  ADA and the female and male [Indic Tiny TTS Tamil](https://huggingface.co/sulabhkatiyar/indic-tiny-tts-tamil)
  voices by sulabhkatiyar. Acoustic weights are CC BY 4.0, trained on
  [AI4Bharat Rasa](https://huggingface.co/datasets/ai4bharat/Rasa) (CC BY 4.0,
  Praveen Srinivasa Varadhan, Ashwin Sankar, Giri Raju and Mitesh M. Khapra,
  *Rasa: Building Expressive Speech Synthesis Systems for Indian Languages
  in Low-resource Settings*, INTERSPEECH 2024). The Vocos mel-24khz vocoder
  is MIT licensed. See the [model licence and data changes](https://huggingface.co/sulabhkatiyar/indic-tiny-tts-tamil/blob/17681b67fe591d4594a9d2da2efe116ce49575fd/LICENSE.md).
  Only pinned configuration and ONNX graphs are downloaded for Tiny (91 MB);
  this local adapter is not a general number or mixed-script normalizer.
  All voices get serial recognition and DNSMOS diagnostics. For ADA the runner
  warms up the readers, then alternates serial and parallel execution on
  identical recordings, using two Whisper threads in both cases. Timings
  exclude synthesis and warm-up. Parallel timing is absent below four CPUs.
  Any transcript or timestamp drift fails the comparison. No renderer,
  FLEURS download, storage access or automatic scheduling change is needed.
  A successful timing job is **not** a passed narration review. Diagnostics
  report line indices for differences from the script and possible number
  or negation changes. The job fails when every voice has a held line. Even
  a clean four-line sample cannot authorize a release.
  Raw signal, background and overall predictions use Microsoft's
  [DNSMOS P.835](https://github.com/microsoft/DNS-Challenge/tree/785ab12275d5cf9341c5e946b0eee9f8825ece3b/DNSMOS)
  ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)), pinned
  unmodified ONNX weights with short audio repeated to 9.01 seconds.
  These exploratory noise diagnostics do not score emotion or pronunciation.
- Visual: render and inspect only the six short pilot inserts.
- Writing: approximately 20 GB total of pinned public GGUF downloads, one
  model at a time, each SHA-256 checked before loading. A non-pilot comparison
  pairs Qwen3-8B with the [Tamil-labelled Qwen3-8B fine-tune](https://huggingface.co/sabaridsnfuji/Qwen3-8B-tamil-16bit-Instruct)
  ([Q4_K_M conversion](https://huggingface.co/mradermacher/Qwen3-8B-tamil-16bit-Instruct-GGUF)).
  Both cards declare Apache-2.0, but the source card lists English and
  does not document Tamil training data. This is a diagnostic only; the
  hosted pilot excludes the fine-tune (about 15 GB total). Numeric editor
  scores are not approval and are unreliable if calibration fails. Both use
  Tamil instructions and English staging by
  [Phi-4 Mini Instruct](https://huggingface.co/microsoft/Phi-4-mini-instruct).
  [Tamil-Mistral-7B-Instruct-v0.1](https://huggingface.co/Hemanth-thunder/Tamil-Mistral-7B-Instruct-v0.1)
  (Apache-2.0 model card, mradermacher Q4_K_M conversion) exhausted the
  unconstrained probe and repeated itself under constrained decoding. Only
  `python creative_rehearsal.py compare-experimental` includes it for
  explicit retesting alongside Qwen3-8B (+4.47 GB; requires `RUNNER_TEMP`).
  This is a candidate trial, not a production rights or quality determination.
  Before long drafts each writer must round-trip Tamil tokens, expose an EOS
  ID and complete one nonrepetitive Tamil sentence within 128 tokens. The
  grammar limits the probe to 40 characters and drafts to three lines of
  96 characters. Format compliance does not count as semantic approval.
  A failed probe holds that writer; no review model is loaded if neither
  writer produces a draft. Timings separate download, verification/load,
  direction, probe, drafting, correction, editorial inference and controls.
  Limited bilingual checks flag unsupported book categories, sale claims
  and causal explanations even when the reviewer says supported. They do
  not count as model vetoes for the independent calibration.
  Local formatting enforces the same three-sentence screen after writing.
  Each exercise gets one planning retry (512 then 768 tokens) and one
  separate voiceover correction. Truncated or malformed plans are discarded;
  retries start from the original brief.
  Mistral-Nemo-Instruct-2407 reviews drafts without seeing the writer identity.
  It must also pass six separate, blind controls, including explicit vetoes
  with reasons and a valid citation for all four unsupported claims. The
  production studio audits each factual Short shot against its cited notes
  alone. The summary shortlists only complete passes;
  one writer passing does not certify the other. The wells case is synthetic.
- Motion: six original two-second pilot inserts at 1080x1920, 30 fps. Checks
  actual decoded frame count, H.264 format and sustained motion in every shot.
  Then approximately 3 GB of pinned models drive a separate 22-shot rehearsal
  using the existing Third Bell script. The experimental Tamil voice is
  [ADA-TTS 28M by abishek-aiml](https://huggingface.co/abishek-aiml/ada-tts-tamil-english-28m)
  ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)); audio is
  resampled, scored and mixed. No voice cloning, English fallback or upload.
  For a diagnostic baseline, sixteen distinct human utterances from the
  [Google FLEURS Tamil dev split](https://huggingface.co/datasets/google/fleurs)
  ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), about 239 MB)
  are decoded and compared with normalized text (eight per recorded sex
  label, not necessarily distinct speakers). For each reader the report
  compares word, code-point and Unicode grapheme edit rates on human clips,
  initial takes and selected takes. Rates are total edits divided by total
  reference units; character metrics omit spaces. Boundary-only differences,
  numeric and possible negation changes are counted separately. These are
  diagnostics, not approval criteria or representative listening scores.
  Whisper and Tamil CTC are loaded once per process; both must match each
  final take. Only a held line gets one slower retake. A passing retake
  wins. Between two held takes, use the retake only if it introduces no
  new issue and reduces at least one edit count without increasing any
  other count for either reader. Otherwise retain the original. Report
  `initial`, `last_attempt` and `final` (actually selected) separately.
  A one-second internal pause below -40 dBFS triggers a review hold.
  Levels and pause lengths do not measure emotion or naturalness. Timing
  totals cover synthesis and verification, not rendering or acquisition.
  A held take may
  appear in a watermarked timing test, but the job must fail. SRTs are aligned
  to take boundaries, not individual words. The English is a fixed translation
  for this pilot only. Without archival the media expires with the runner.
  Neither test selects production models or qualifies a film.

### Private preview recovery (disabled by default)

Only set `ENABLE_PRIVATE_PREVIEW=true` after confirming the existing `speech-test`
environment has the dedicated key and private Free project described above,
and that storage, object limits and transfer allowance cover the run. The
archive step alone receives `SPEECH_TEST_KEY` and `CHECKPOINT_STORAGE`. An
inspected, non-release video, both SRTs, final isolated WAV takes and reports
can be recovered even after a speech hold. No unencrypted artifact is uploaded.
The six files together must fit 50 MiB before encryption. Reserve 68 MiB per
run including immediate read-back egress; each restore costs additional egress.
Storage checks refuse truncated listings, projected bucket size above 750 MiB
or preview namespace above 136 MiB. They cannot verify other buckets, concurrent
writes, project billing or remaining monthly bandwidth. No automatic deletion.

Use the private preview reference from Actions with `STATE_ENCRYPTION_KEY`
set to the dedicated speech key and `CHECKPOINT_STORAGE` supplied securely:

```sh
python preview_archive.py temp/restored-preview --restore "$DIGEST"
```

The destination must not exist. Recovery verifies the complete bundle in a
private staging directory before exposing it. A preview digest is not a pilot
approval or publishing permission. Old runner-only previews cannot be recovered.

For an optional private timing check only, `STUDIO_MODE=local STUDIO_HOME="$PWD/temp" python reel_rehearsal.py temp/new-preview`
uses the existing offline Vani or espeak-ng voice. The
directory must not exist. This scratch track does not test ADA or ASR;
GitHub Actions refuses this fallback. No laptop output is a production input.

Speech notices show edit locations as `operation@position:expected/heard`
(one-based position and token counts, not recognized words). These are
diagnostics only. No approximate match, spelling variant or second recognizer
can override an unresolved transcript failure.

Indic-Speak is not provisioned. The gated `bodhan-ai/indic-speak` model needs
separate access, upstream licence review and a verified CPU memory budget.
`sulabhkatiyar/indic-tiny-tts-tamil` is an untested alternative. ADA uses
separate Tamil and English networks; the Tamil test is not evidence
of seamless code switching. Do not use non-commercial MMS-TTS for monetized work.

## Editorial and export holds

Studio Shorts need evidence linked to shots from at least two HTTPS hosts;
Wikipedia language editions count as one. This screens out unused references,
not syndicated articles or shared ownership. The editor still needs to check
independence and factual support. The studio also checks the final Tamil SRT
against approved scene narration and rejects stream start skew over 100 ms.
Delivery scans decoded video for 1.5 s of black or 4 s of frozen picture,
including intentional long holds. These checks do not replace audiovisual review.

## Optional cluster deployment

GitHub Actions (hosted Linux) -> temporary Kubernetes pod (studio and
loopback-only Ollama) -> private cloud volumes -> existing review, manifest
and receipt gates -> YouTube / Instagram. The checkout, developer OS, laptop
model downloads and local `.env` are not production inputs.

This is a deployment path, not a provisioned service. There is **no guaranteed
free cluster, GPU, storage, registry, bandwidth or Actions allowance**. If you
don't already have suitable no-charge capacity with hard spending limits,
leave the cloud jobs disabled. A budget alert alone is not a hard limit.
Nothing in this repository creates nodes, enables billing or provisions disks.

## Develop on another device

Clone the repository and open it in a Dev Containers-compatible editor or
an authorized cloud workspace. The checked-in dev container installs the
studio requirements and runs offline tests, with publishing disabled. Use
Codespaces only within an enforced free allowance. For a lightweight check
on any Python 3.12 installation:

```sh
git clone https://github.com/malkraj03/tamil-video-generator.git
cd tamil-video-generator
# Until merged, switch to autonomous-local-studio after it has been pushed.
python3 -m unittest test_cloud_studio -q
```

For the studio tests in the container use
`.venv/bin/python -m unittest test_studio test_cloud_studio -q`. Legacy tests
also need `requirements.txt`. The GitHub repository retains its variables,
environment secrets and schedule across clones; a new repository or fork
does not inherit them. Do not copy caches, `.env`, OAuth files or live state.

## One-time cloud setup

1. Use a protected default branch and a dedicated managed Kubernetes namespace
   reachable by GitHub-hosted runners. Restrict the `cloud-studio` GitHub
   environment to that branch. Use an existing fixed pool labelled
   `tamil-studio=zero-budget`, with autoscaling and paid overflow disabled.
   Enforce namespace quotas, default resource requests/limits, restricted
   pod admission, trusted images, no privileged workloads, and private
   storage. Allow enough memory for both inference and rendering. The supplied
   runtime targets Linux x86-64 CPU; prove throughput on real films within
   the 350-minute timeout. A qualified GPU image needs matching cluster
   resource settings; no paid GPU fallback is requested.
2. Attach two **existing** cloud persistent volume claims. The state claim
   must be encrypted, backed up, writable by UID 10001, support SQLite and
   file locks, and use CSI `ReadWriteOncePod` (not merely `ReadWriteOnce`).
   Put a unique 8-100 character alphanumeric, underscore or hyphen ID in
   `.studio-volume` at its root. Restore the original ID and journal together;
   never recreate a marker to bypass a missing receipt. The model claim must
   be readable by UID 10001. Use a new immutable snapshot per model set, with
   a distinct `.model-set` ID using the same character rules. Keep backups
   and monitor capacity: sandbox outputs, checkpoints and media accumulate.
3. Set GitHub **repository** variable `CLOUD_ZERO_COST_CONFIRMED=true` only
   after checking all external limits, including GHCR and artifact retention.
   Run **Build cloud studio runtime** once from the default branch or supply an
   equivalent tested image. The manual job runs offline tests before pushing
   the dependencies-only image to GHCR. Configure namespace image pulls
   for private images. The application source is streamed from the exact
   scheduled Git commit, so normal Python edits need no runtime rebuild.
   Rebuild on dependency, browser, system library or Dockerfile changes.
4. Set the `cloud-studio` environment secret `CLOUD_KUBECONFIG` to a trusted
   self-contained, TLS-verifying kubeconfig with that namespace selected.
   Use scoped, rotated credentials; no filesystem references, laptop auth
   plugins or admin credentials. Grant only pod create/get/list/watch/delete,
   pod exec create/get and get on the state PVC. Creating pods is powerful:
   enforce namespace isolation and admission policy. The workload itself
   receives no Kubernetes service token, registry credentials or kubeconfig.
5. Configure the following GitHub variables:

| Variable | Value |
|---|---|
| `CLOUD_RUNTIME_IMAGE` | Pullable runtime reference from build summary, `registry/path@sha256:...` |
| `CLOUD_OLLAMA_IMAGE` | Trusted Ollama image by digest with `/bin/ollama`, offline mode and read-only model support |
| `CLOUD_STATE_CLAIM`, `CLOUD_MODEL_CLAIM` | Two distinct PVC names in this namespace |
| `STUDIO_VOLUME_ID`, `CLOUD_MODEL_SET` | Exact marker contents, not paths |
| `STUDIO_POLICY` | JSON from [studio policy example](STUDIO.md#one-time-installation), with real digests, voices and limits |
| `STUDIO_SANDBOX_SLOT` | `A` for Reel and Short, `B` for documentary |
| `CLOUD_PUBLISH`, `STUDIO_LONG` | Both `false` initially. The old `STUDIO_PUBLISH` flag does not enable cloud uploads. |

## Provision models entirely in the cloud

Use a separate authorized cloud setup job with the model volume mounted
writable at `/models`, not the production pod. Use a short-lived read-only
Hugging Face secret for gated weights in this job only. Never build it into
an image. Review model licences and network policies. No local cache is needed.

```sh
python3.12 -m venv /tmp/model-setup
/tmp/model-setup/bin/pip install 'huggingface_hub>=0.34,<2'
export STUDIO_MODELS=/models
# Set CLOUD_ZERO_COST_CONFIRMED=true in this job only after checking limits.
for role in indic-parler whisper-ta omni-av; do
  /tmp/model-setup/bin/python scripts/cloud_models.py "$role" || exit 1
done
```

The installer checks pinned file sizes and Hub digests before making a
directory visible. A failed install leaves a hidden partial directory for
inspection; retry on a clean staging volume. These are candidates, not
approved models. Whisper Turbo previously failed Tamil transcript tests.
Provision Ollama separately in the same cloud setup environment with
`OLLAMA_MODELS=/models/ollama` on the server and `OLLAMA_NO_CLOUD=1`.
Pull authorized offline weights for the policy roles, verify `/api/tags`
digests and vision capabilities, then freeze the volume. The deployment
doesn't fetch models at startup. The internal `STUDIO_MODE=local` means
inference stays inside the cloud pod, not on the developer machine.

## Cutover and recovery

Before merging, a push to `autonomous-local-studio` in the public, non-fork
repository runs a read-only build rehearsal on standard GitHub-hosted Linux.
It never pushes an image, reads deployment secrets or creates a pod. Run
`bash scripts/rehearse-runtime.sh` to reproduce it against the current commit.
For an approved custom CA bundle set `BUILD_CA_FILE` to its path; Docker
mounts it only for dependency installation. Never disable TLS verification.

Set `STUDIO_MODE=cloud` at repository level last. Unset mode pauses delivery;
use `legacy` explicitly to retain the old hosted pipeline, or `local` for
the self-hosted worker. Avoid running any independent Cloud Run schedules.
Reconcile old active uploads, episodes and receipts before cutover; the
cloud path does not import old approvals or infer a successful upload.

Manual dispatch is sandbox-only. Select A (Reel and Short) or B (documentary).
A fresh sandbox can run immediately. Repeating it revalidates the same media.
The controller checks sandbox A and, if long-form is enabled, B before staging
any live release and again before passing credentials to the publishing worker.
Trials are tied to the exact commit, images, model set and model policy, except
for the commercial qualification flag. A regular live schedule with a missing
trial runs only that sandbox, one slot per run, and exports no live manifest.
Failed integrity checks are not treated as missing trials. Sandbox media is
not uploaded. In a public repo, live Reel artifacts may be downloadable by
signed-in users during the one-day retention window, even if Meta fails.
Scheduled checks start daily at 15:30 IST. The shared studio calendar repeats
Reel + Short, documentary (if enabled), Reel + Short, rest. This is a production
window, not a guarantee of release. Recovery checks at :17 and :47
also start pods and consume resources, even when idle. Test both slots.
Stock keys are not required for the studio's procedural 3D shots.
Inspect sandbox results on the state volume. No real publication should
be enabled until complete films, voices, reviewer performance and costs
are verified. For live schedules only, configure `YOUTUBE_CLIENT_ID`,
`YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`, `INSTAGRAM_IG_USER_ID`
and `INSTAGRAM_ACCESS_TOKEN` in the protected environment, attest the
qualified policy, then deliberately set `CLOUD_PUBLISH=true`.

The state volume holds `/state/usage.db`, `/state/live` and separate
sandboxes. The pod is disposable; deletion never targets either claim.
The controller checks the volume IDs, stages only a validated live Reel
through a one-day Actions artifact, and rechecks the manifest at delivery.
Unknown receipts remain blocked. Keep the revision, images, policy and
model set stable during incomplete cycles. If a hard cancellation leaves
a pod behind, its 350-minute deadline bounds execution; reconcile receipts
before any retry and have the cluster reclaim terminated pods.
