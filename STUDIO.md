# Local Tamil studio: deployment and audit

For cloud operation see [CLOUD_STUDIO.md](CLOUD_STUDIO.md). The same model
policy and quality checks run there inside a temporary cloud pod. The
self-hosted Linux runner setup below is only for `STUDIO_MODE=local`.

**Status: opt-in integration, not a certified production stack.** No Gemini
account, SDK, quota observation, pilot JSON, story fingerprint or per-release
operator grant is required by `studio.py`. No hosted inference endpoint is
contacted. A persistent, trusted machine with sufficient memory, storage,
electricity and compute is required. A hosted Actions runner cannot be assumed
to supply that machine. No model passing a Tamil production benchmark is
bundled with this code. Do not retire a working channel or turn on publishing
until the replacement has produced acceptable complete films.

```text
15:30 IST -> daily_cycle: Reel + Short / documentary / Reel + Short / rest
  -> Instagram: original serialized fiction -> episode payoff and confirmed handoff
  -> YouTube Short: verified evergreen question -> illustrated demonstration
  -> documentary: search leads -> retrieved pages -> evidence selection -> script
  -> shot direction + motion preflight -> independent editorial + safety veto
  -> expressive TTS -> blind ASR -> exact normalized speech -> bilingual SRT
  -> 3D scene blocking and rendering -> measured cuts, score, effects -> FFmpeg master
  -> decode, levels, geometry, sync -> full AV review -> visual SEO + audit
  -> persistent manifest -> recheck exact files -> receipt-protected delivery
  -> platform IDs -> optional seven-day feedback -> future creative prompts
```

## Release calendar

The first local studio claim anchors a repeating four-day IST calendar in the
delivery journal. The two short-form films share a day, not a script. Day 2
is reserved for long form, day 4 for rest. With all formats enabled a normal
28 days has 14 Reels, 14 Shorts and 7 documentaries. Disabling a format
doesn't move the others into its slot. Long-only trials begin on a long day.
Existing journals use their last scheduled bundle to establish the anchor.
Missed dates aren't backfilled. A pending bundle keeps priority and can block
later slots until its next matching day; never substitute an unreviewed film.
15:30 is the production start window, not a guaranteed upload minute.

## Learning between productions

The local writer reads the last ten distinct first-draft reviews for the
same format from previous cycle directories in `work/`. A problem must occur
at least twice to produce a reminder. Only fixed editing advice enters the
prompt, never raw reviewer instructions. Approved drafts count toward the
window so old issues age out. Removing old checkpoints removes those lessons.
These are editorial observations, not audience results or factual sources.

With live insights enabled, the daily job checks for completed seven-day
windows. Compare only the same platform, format and category with at least
four distinct publications. For Reels, divide average watch time by runtime
before comparing different lengths. This ratio can exceed 100% with replays;
it is not the percentage of viewers who finished. Treat changes as ideas to
test, not proof of what caused them. No automatic model retraining or changes
to approval thresholds occur. New factual claims still require fresh evidence.

The live insights job writes `audience-patterns.json` next to `feedback.json`.
It compares opening lines (why, how, what-if, other question or statement)
within the latest 30 eligible releases for each platform, format and category.
Require at least 100 views (YouTube) or accounts reached (Instagram) per item,
three distinct examples and three alternative openings. An experiment needs
at least 10% higher median exposure and shares per thousand, at least one
share per thousand, and no decline in median relative watch time. These are
exploration heuristics, not significance tests. Matching pitch styles can
break ranking ties but cannot override quality, evidence or novelty checks.
The report also shows likes and, when available, saves or subscriber gains.

## Discovery and qualification

Long-form local narration now separates questions and reveals from nearby
explanations at scene boundaries. The line controls delivery, not the approved
transcript. Parler uses an acoustic description; the Maya sandbox uses
punctuation only. The reading and the final mix still need blind verification.

For the private canal comparison, the alternative is `mlx-community/svara-tts-v1-4bit`
at revision `d84be02bd6e3688262c84941f14d5b1d24a2c362` in `temp/svara-local`
with `mlx-lm==0.32.2` and the pinned 24 kHz SNAC snapshot (`snac==1.2.1`).
This is a local audition, not an approved studio voice. With the existing
Apple Silicon audition environments, an empty `temp/canal-session` and a
fresh output name, the build sequence is:

```bash
source .venv/bin/activate
export HF_HUB_OFFLINE=1
PYTHONPATH="$PWD/temp/svara-lib" temp/maya-env/bin/python svara_audition.py full Female
temp/indic-speak-env/bin/python svara_audition.py decode
temp/studio-mlx-asr/bin/python svara_audition.py listen
python canal_film.py narrated
temp/studio-mlx-asr/bin/python canal_audit.py listen narrated
python canal_audit.py audit narrated
```

For an alternate performance, append chapter-shot pairs (zero-based, e.g.
`2-8 5-7`) to the first generation command, then decode and listen again
before rendering. Similarity ranks private readings only; it cannot approve
an export. The renderer refuses to replace a previous film.

Discovery rotates Tamil autocomplete prompts, India search leads and optionally
up to three public YouTube channel feeds (`STUDIO_CREATOR_CHANNELS`, comma-separated
UC IDs). Feed titles must be at most 30 days old. These leads are not audience
metrics. Only verified factual productions contribute cited notes with their
source URLs to `content_history` in the existing delivery journal. Old notes
can inspire related questions; writers must obtain evidence again.

Run `python voice_check.py` in a configured local studio to compare both
speakers against three Tamil diagnostic lines each. This consumes local route
budget and writes no media. It tests transcription agreement, not naturalness
or licensing. A match never overrides final speech or audiovisual review.

Run `python account_check.py` to check read access without an upload.
Set `YOUTUBE_CHANNEL_ID` to the intended channel ID (also a repository
variable for scheduled delivery). The studio checks all outstanding
destinations before sending any files. Read access does not prove write
permission. Never include tokens in reports.

## Repository audit and migration boundary

| Area | Legacy coupling | Studio decision |
|---|---|---|
| `gemini_engine`, `instagram_story_engine` | SDK client, topic and season prompts, grounded search, reference selection, chapter writing, shot queries, metadata | Local dispatch. Shorts require cited research and a second host. Recent India searches can inform discovery, not verify events. |
| `first_season`, `pilot_handoff`, `pilot_motion`, `automation_runner`, `vertical_motion` | Fixed initial season, pilot asset and optional reviewed camera directions | Keep private fixtures outside the scheduled path. Use the studio's own series cursor, not legacy inventory. |
| `fact_short`, `generate_once`, `screenplay_engine`, `editorial_review` | Direct and indirect creative model calls, scorecard, revision budget | Independent selection and review routes. Up to two copy revisions for verticals, one for long. Distinct chapters, footage and measured runtime for long form, not a montage of Shorts. |
| `natural_speech`, `tts_engine`, `caption_engine`, `speech_verification` | Gemini interactions, audio parts, fallback voices, Lite captioning | Local fixed speaker mapping, lossless speech cache, local recognition, word/timing validation, translation only after alignment. Legacy casting names are stable slot labels, not Google voices. No Edge/cloud fallback. |
| `cinematic`, `illustration`, `instagram_reel_engine`, `video_engine`, `animation/` | Motion preflight, 3D sets, camera moves, scoring | Render the approved action after speech alignment. Check the finished geometry, depth, shadows and acting in both sandbox slots. The set library is limited, not a universal 3D generator. |
| `render_review`, `seo_package`, `seo_performance` | Gemini Files uploads, audio/video, reference portraits, JPEG inputs and review | Local full-file AV worker; separate visual copy and review models; measured feedback only. Dedicated content moderation is new, not a legacy Gemini moderation API. |
| `free_tier`, `quota_limits`, `production_budget`, `model_routing`, `campaign`, `recovery_check`, `editorial_benchmark`, `scripts/quota_observation.py` | Google project/key fingerprints, Flash/Lite/TTS reservations, manual proof and route controls | Preserve legacy controls and Supabase references. Independent SQLite admission and content-addressed files for the local worker. Do not import old approvals. |
| `daily_delivery`, `daily_cycle`, `publish_prepared`, uploaders, `short_inventory` | Some legacy publication paths require Gemini configuration or promotion proof even after rendering | Reuse exact-file gates, episode handoff, platform receipt journal and scheduling. YouTube's Google OAuth client is not generative AI. Old inventory is not an implicit input. |
| `generate_video.yml`, `staging_recovery.yml`, `resilience-controls.yml`, `schedule-health.yml` | Hosted delivery, read-only recovery eligibility, operator switches, weekly scheduler check | Local mode disables legacy delivery, deployment credential check and recovery. Weekly health follows the selected workflow. Old resilience controls target legacy infrastructure only. |
| Other entry points | `voice_audition`, `creative_audition`, `offline_pilot`, previews, legacy CLIs, Cloud Run, cloud storage/TTS and scheduler scripts | Not invoked by the studio. Do not deploy them in parallel. Legacy tests and `requirements.txt` still support the SDK. `requirements-studio.txt` omits it. |

## Provider assessment

These are candidate capabilities, **not** account entitlements or Tamil quality
scores. Check the linked provider documentation at deployment. Unspecified
limits are unknown, not unlimited. No remote provider is configured as a
fallback. A commercial license for weights does not clear a voice, likeness,
recording, source, service terms or generated footage.

| Candidate | API / quota / context | Capability and risks |
|---|---|---|
| [Groq](https://console.groq.com/docs/rate-limits) | OpenAI-style API; organization/model RPM, RPD, TPM, TPD and audio limits; no guaranteed monthly allowance. Context per model. | Fast text and ASR candidates; JSON, tools, vision vary. Tamil literary quality and long scripts untested. Shared capacity, model retirement, hosted terms and underlying model licenses apply. |
| [Cerebras](https://inference-docs.cerebras.ai/models/overview) | Shared inference trial, not a permanent entitlement; free context around 64–65k on listed models. Check account RPM, token and daily limits, expiry and monthly allocation. | Fast long-context candidate, model-specific tools/structured output. No Tamil, AV or commercial SLA assumed. Preview/catalog changes and trial expiry matter. |
| [OpenRouter](https://openrouter.ai/docs/api_reference/limits) | Explicit `:free` only; published low-credit tier 20 RPM, 50/day; no dependable monthly pool. Context per upstream. | Broad model choice, variable Tamil and long-form performance, tools and JSON not uniform. Availability, latency, privacy and licenses depend on upstream. Avoid automatic paid routing. |
| [Hugging Face](https://huggingface.co/docs/inference-providers/pricing) | Current pricing lists no included free-user inference credits. Context, quotas, tools and JSON depend on endpoint. | Download eligible weights instead; provider quality and commercial rights vary. No managed inference assumed. |
| [Ollama](https://docs.ollama.com/capabilities/structured-outputs) | Local HTTP, no external RPM/day/month, limits configured per model; context constrained by memory and weights. | Selected for writing, independent editors, moderation and vision SEO. JSON schema support; no tools granted. Latency and Tamil vary with quantization. Pin local digests. The installed Qwen3 8B trial returned valid JSON but poor Tamil and a weak reveal. Not recommended as a qualified writer. Test larger multilingual writers and unrelated critics first. |
| [Indic Parler](https://huggingface.co/ai4bharat/indic-parler-tts) | Local speech, no provider quota; limited by speech length, hardware and tokenizer. | Selected reference engine for Tamil, English, named speakers and expressive narration. Test code switching, naturalness and speaker consistency. Confirm rights before monetization. Also audition Indic-Speak. Piper is light but needs a suitable licensed Tamil voice; Coqui implementations and XTTS checkpoints have distinct language and licensing constraints. No silent voice downgrade. |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Qwen2.5 Omni](https://huggingface.co/Qwen/Qwen2.5-Omni-7B) | Offline ASR and AV, no external quotas. AV context checked against the actual model configuration. No tools needed. | Test large multilingual ASR against Tamil negations, names and numbers. Omni is a candidate, not a certified Tamil editor. Media preprocessing samples video; it cannot establish every frame is sound. Oversize films must be withheld, not silently shortened. |

## Illustrated genres

The village illustration benchmark is `videos/pot-study/paatti.mp4`, a private
style reference, not release approval. The motion renderer shares the clay
vessel, cross-section and tomato art with that study. Named `paddy` and
`oil_lamp` props and `courtyard_dusk` extend the same scene language. Camera
motion and flame flicker do not count as subject action.

New Instagram seasons prefer Horror and Comedy in turn, based on verified
history. Active seasons keep their established genre and handoff. Educational
Shorts prefer Agriculture, with other researchable subjects as fallbacks;
fiction is not a substitute for failed research. Preferences apply only to
novel, usable pitches and never override evidence, review or release gates.

## Audience decisions

Reviewers return 1–10 scores, not a self-declared pass. Hook, storytelling,
originality and retention carry 15 points each; spoken language and visual
potential 10 each; emotional value and ending 5 each. Those maxima total 90.
`quality_report.total_score` is `100 * raw_score / 90`, compared before rounding.
90+ is excellent, 85+ very good, 80+ revise, below 80 retire this candidate.
The independent 8.5/10 floor on all 13 editorial criteria still applies.
Facts, required fixes, scene-by-scene direction, moderation and completed media
are vetoes. No score predicts observed watch time.

Local draft decisions live in `STUDIO_STAGE_DIR/<draft-id>.quality.json`.
`editorial_review.quality_report` (documentary: `quality_report`) records the
script verdict, points, revision history and shot findings. `pending_media` is
not permission to publish. See the hash-bound `<role>.review.json` for the
actual export review and the verified content-history row for the cycle ID.
The director only reviews the plan; it never certifies the encoded animation.
Failed attempts are not publications. A rejected local Short can move through
the remaining ranked ideas (at most three total); an episode has at most one
alternate staging, preserving published canon. A local documentary gets one
replacement after editorial rejection. Quota or provider holds do not authorize
a replacement. Existing per-provider budgets still apply to each review.

## Apple Silicon speech sandbox

For private trials only, `DRY_RUN=true` allows the following two optional
media routes. These do not replace the Linux worker defaults or qualify a
commercial voice. Both require local files under `STUDIO_MODELS` and separate
Python 3.12 workers. Keep the normal policy's per-model quota limits.

- `speech: ["maya-tamil-8bit"]`, `voices: {"Sulafat":"Jahnavi","Charon":"Vasant"}`.
  Use `STUDIO_SPEECH_PYTHON` with `mlx-audio==0.6.13`, `mlx==0.33.0` and
  `pydub==0.25.1`. Model digest
  `22a0b2b34617cb09fe95d6fb5cbeed55269845a35eb5a6692230ea08dfa1c99f`.
  `maya_audition.py` pins the revision, tokenizer and local Mimi codec;
  put `maya-mimi.safetensors` next to the model directory. The worker reads
  approved punctuation, not prose acting instructions. A retake uses a
  different seed, not time stretching or pitch shifting.
- `asr: ["ta-audition-asr"]`. Use `STUDIO_ASR_PYTHON` with `mlx-whisper==0.4.3`,
  `mlx==0.33.0`, `numba==0.61.2`. The pinned four-bit `weights.npz` digest
  is `862bbc832b05f3f4ec19dd632b701d61a6d3f5c7906360a10d72a79870642a80`.
  The worker receives audio without the intended words. Word timings and
  normalized speech must agree before translation. A second rejected take
  blocks the cycle. Restarting does not clear the rejection.

## One-time installation

1. Use one dedicated, restricted Linux Actions runner labelled `tamil-studio`.
   Never route untrusted PR jobs to this runner. For public repositories use
   a restricted runner group in an appropriate private deployment environment.
   Protect the default branch. Use an encrypted persistent volume **outside**
   the checkout. Create an empty `.studio-volume` marker there and ensure
   exclusive access and backups. The marker prevents accidental runner reset.
   No automatic import from the old `automation-state` branch: reconcile active
   uploads, series and unsent inventory before cutover.
2. Install Node 22 with npm, Chromium system libraries, FFmpeg/ffprobe, Tamil Noto fonts, Skia system dependencies, Python
   3.12 and Ollama. Use `python3 -m venv .venv`, `source .venv/bin/activate`,
   `pip install -r requirements-studio.txt`. Keep the runner's actual venv
   outside the checkout. Run Ollama on loopback port 11434 with cloud disabled.
   Use the exact installed names and digests from `/api/tags`. Do not use
   proxy routes. Provision and qualify all models before scheduling.
3. Use isolated model environments. `STUDIO_MEDIA_PYTHON` is an absolute
   interpreter path. Optional per-role overrides `STUDIO_SPEECH_PYTHON`,
   `STUDIO_ASR_PYTHON`, `STUDIO_AV_REVIEW_PYTHON` allow incompatible dependency
   sets. Under `STUDIO_MODELS` create read-only, versioned model directories
   matching the three media names in the policy:
   - `indic-parler`: PyTorch, soundfile, transformers and
     [parler-tts](https://github.com/huggingface/parler-tts); full Indic Parler
     snapshot plus its text encoder tokenizer under `description/`.
   - `whisper-ta`: faster-whisper, compatible PyAV and a multilingual
     CTranslate2 model including tokenizer files.
   - `omni-av`: PyTorch, accelerate, transformers with Qwen2.5 Omni support,
     `qwen-omni-utils` with video decoding, and the full Omni processor/weights.
   Versions and device compatibility require host testing. Media workers run
   offline with a minimal environment, no platform credentials. Directory
   integrity and model licenses are operator responsibilities.
4. Actions variables: `STUDIO_MODE=local`, `STUDIO_HOME`, `STUDIO_MODELS`,
   `STUDIO_PYTHON`, `STUDIO_MEDIA_PYTHON` (absolute paths), `STUDIO_POLICY`
   (JSON below), `STUDIO_LONG=false`, `STUDIO_PUBLISH=false`. Use model names
   from your installation, not these placeholders. Each fallback needs its own
   limits entry. `disabled:true` withdraws a route. Capacity numbers are
   examples, not promised throughput. Voice slots map to actual licensed
   speaker descriptions; qualify both. No API key needed for local inference.

```json
{
  "qualified_for_tamil_and_commercial_use": false,
  "writer":["writer:tag"], "editor":["critic:tag"], "moderation":["critic:tag"],
  "seo":["vision:tag"], "seo_review":["vision-critic:tag"],
  "speech":["indic-parler"], "asr":["whisper-ta"], "av_review":["omni-av"],
  "voices":{"Charon":"Tamil speaker A description","Sulafat":"Tamil speaker B description"},
  "limits":{
    "writer:tag":{"digest":"installed-digest-1","context":32768,"minute":6,"day":60,"month":1500},
    "critic:tag":{"digest":"installed-digest-2","context":32768,"minute":6,"day":60,"month":1500},
    "vision:tag":{"digest":"installed-digest-3","context":32768,"minute":4,"day":20,"month":500},
    "vision-critic:tag":{"digest":"installed-digest-4","context":32768,"minute":4,"day":20,"month":500},
    "indic-parler":{"minute":5,"day":60,"month":1500},
    "whisper-ta":{"minute":10,"day":160,"month":4000},
    "omni-av":{"minute":2,"day":8,"month":200}
  }
}
```

5. For local rendering run `npm ci --prefix animation --ignore-scripts`
   and `animation/node_modules/.bin/playwright install chromium`. Enable
   `STUDIO_LONG=true` for the four-day calendar. The daily check is 15:30 IST;
   Actions is not a real-time scheduler. Recovery checks at :17 and :47
   resume existing work only. Manual dispatch is sandbox only, subject to
   the slot time. Sandbox and live state are separate; sandbox is not a
   promotion queue. One successful sandbox bundle is retained per revision
   per format group. Set `STUDIO_SANDBOX_SLOT=B` to test a documentary in a
   separate sandbox (unset for a Reel/Short pair). This does not change live cadence.
6. Only after qualification, enable the commercial/Tamil policy attestation
   and `STUDIO_PUBLISH=true`. These are installation controls, not per-story
   signatures. Required live secrets: `YOUTUBE_CLIENT_ID`,
   `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`, `INSTAGRAM_IG_USER_ID`,
   `INSTAGRAM_ACCESS_TOKEN`. Provide approved API permissions and ensure
   Actions artifact quota/overages are controlled. Instagram uses a temporary
   raw MP4 artifact and probed HTTPS URL. Nonpublic footage must be allowed on
   that transport. Never enable both old and new publishers.
7. Optional `STUDIO_EMAIL_ALERTS=true` with `ALERT_GMAIL_ADDRESS` and
   `ALERT_GMAIL_APP_PASSWORD` sends failure notifications. `STUDIO_INSIGHTS=true`
   uses Meta media insights permissions and `STUDIO_ANALYTICS_REFRESH_TOKEN`
   with `yt-analytics.readonly` on the YouTube OAuth client. YouTube uses
   calendar days, Meta a lifetime sample near day seven. Bundle completion
   time approximates publication. Only compare like categories/formats after
   three peers; do not treat these as causal measurements.

## Recovery and acceptance

Before claiming a slot the studio checks pinned local Ollama models, vision
support for both SEO roles, voice mappings, worker packages and model files.
This metadata probe does not run inference or qualify writing or audio quality.
Missing routes defer the slot for same-day recovery. Already frozen bundles
can still be delivered without reloading the models.

In a nine-response smoke test (seed 42, temperature 0.3, 260 output tokens),
the installed Qwen3 8B, Llama 3.2 and Llama 3 failed to produce dependable
Tamil across a mystery, eclipse explanation and documentary opening. In the
documentary test, 12 wells in 1990 and 7 in 2020 became ponds, parks or an
empty response. Numeric agreement alone is insufficient. None advertised
vision support. These observations are not general model rankings.

Repeat the screen with `python creative_audition.py qwen3:32b trial-01 --case screen`
using a fresh run name. This uses only loopback inference. The short probes
flag known omissions, substitutions and repetition, not all factual errors.
Even a clean screen never changes the model policy. Qwen3 32B (Ollama ID
`030ee887880f`) lost the brass key, used incorrect eclipse terminology and
substituted boreholes for wells. A Tamil-language follow-up preserved the
wells but dropped uncertainty. Neither attempt qualifies it for production.

### Private two-voice study

`tea_dialogue.py` is a fixed original 15-turn performance fixture, not
writer output. In a Python 3.12 environment with NumPy, pydub and ONNX
Runtime, provision `tiny_voice.provision(Path("temp/short-tiny-voices"))`
and run `python tea_dialogue.py`. Then in the studio environment use
`DRY_RUN=true STUDIO_MODE=local python tea_preview.py --name tea-study-01`.
Use a new folder name for each render. The study is marked as a preview;
its captions are script-derived, not an ASR receipt. It cannot promote
either narrator or authorize publication. Retain the voice attribution
in `technical.json` with the film. The Indic Tiny performance in this study
was rejected for robotic delivery. Keep it as a negative example, not a voice
fallback, even if transcription or mastering subsequently improves.

For a dry comparison on Apple Silicon, use an isolated Python 3.12 environment
with `mlx-audio==0.6.13` and `pydub`. Place the MLX conversion
`aruntemme/maya2-native-mlx-8bit` at revision
`ee18411e5f4f69dcd526b66d2b18dbb8e2f21c8e` in `temp/maya-tamil-8bit`.
Use `tokenizer-e351c8d8-checkpoint125.safetensors` from
`kyutai/moshiko-pytorch-bf16` revision `2bfc9ae6e89079a5cc7ed2a68436010d91a3d289`
as `temp/maya-mimi.safetensors`.
Run `HF_HUB_OFFLINE=1 python maya_audition.py videos/voice-comparison`.
This uses built-in voices only. It groups consecutive lines into conversational
turns and preserves raw takes alongside a level-matched WAV. Never use these
recordings as production approvals. A transcription match does not certify
naturalness.

The studio renderer can independently use `tea_stall`, `shopkeeper` and
`night_spirit`. Dialogue layers react to speaker identity and amplitude,
not phoneme timing. Actor reuse alone does not qualify as a prop callback.
Final audio must stay at or below -1 dBTP in stereo and in both simulated
mono playback paths. The mono simulations are not listening tests.

### Factual review

Local factual Reels and documentaries also require an editor check for each
scene before moderation. The check uses numbered retrieved notes and the
scene's evidence IDs, when present. Missing rows or invalid references fail
closed. Unsupported statements and quantities absent from the cited notes
go through the existing bounded correction loop. Digit checks alone cannot
verify entities, causality or units. Semantic judgement is model-dependent.
Run `python creative_audition.py qwen3:32b library-01 --case evidence` to
exercise the critic on synthetic Tamil library examples, not real sources.
The 32B trial caught four planted errors without rejecting two valid examples.
This small challenge does not establish general accuracy or grant approval.

An isolated Tamil-only audition compared macOS Vani with two voices from
[Indic Tiny TTS Tamil](https://huggingface.co/sulabhkatiyar/indic-tiny-tts-tamil)
(CC BY 4.0; trained on [AI4Bharat Rasa](https://huggingface.co/datasets/ai4bharat/Rasa),
Varadhan, Sankar, Raju and Khapra, INTERSPEECH 2024). The trial used the
ONNX graphs with native Tamil text, not an expressive or bilingual voice
qualification. Whisper Small recovered the three quantities but did not
produce an exact normalized transcript for any take. Do not infer the
speaker was at fault from one recognizer. Neither voice engine is a studio
fallback. ASR workers need FFmpeg on PATH for mono 16 kHz decoding.

The same three files also failed exact matching with faster-whisper Large
V3 Turbo (`mobiuslabsgmbh/faster-whisper-large-v3-turbo`, revision
`0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf`). One transcript changed 12 to 22.
Keep these models out of live verification pending independent Tamil tests.
For expressive voice trials, the account holder can review the terms and
request access to [Indic Parler-TTS](https://huggingface.co/ai4bharat/indic-parler-tts).
Use a local Hugging Face login with read-only access for provisioning only.
Do not put a token in the repository, messages or offline worker environment.

Local model calls are charged before execution to `usage.db` (rolling minute,
UTC day and month). Provider failures cool exponentially up to 64 minutes or
longer for numeric Retry-After. A list of local alternatives can absorb a
transport outage, not override a rejection. Speech has a single pinned identity.
Quota, health and failed calls survive process restart. This is not a complete
bill monitor: platform quotas, video render resources, disk, stock requests,
electricity and Actions billing remain external. No auto-purchase path.

Private state under `STUDIO_HOME/live` contains `delivery.json`, series state,
speech and stage caches and a per-cycle `work/<cycle>/manifest.json`. The
journal binds policy, revision, destinations, production sheet, MP4, captions,
reviews, SEO, long thumbnail and delivery metadata. Hashes detect changes;
they are not operator signatures or a replacement for secure storage. A new
cycle has new digests without Actions variable writes. The sandbox is isolated
by revision. Do not change revision/policy mid-cycle. Do not wipe receipts.
Controls and journals here are local, not replicated to Supabase. Back up the
entire volume; cap storage externally. A machine loss without backup, a
process dying before a checkpoint, and an uncertain remote upload cannot be
guaranteed lossless. Incomplete work may be recomputed.

Every director criterion must reach 8.5, AV and SEO criteria 9, with all
mandatory defects resolved. Subject motion is checked before speech, plus
one bounded motion repair per malformed shot. Existing copy, timing and
pronunciation repairs still apply. Final vetoes are not retried for a better
score. After a terminal rejection, an ambiguous upload or repeated failures,
inspect `NEEDS_OPERATOR` and reconcile the affected release before recovery.
No automatic reset, bypass or new remote upload after an unknown outcome.

Test with `python -m unittest test_studio -q`. This checks the orchestration
boundary, not end-to-end model quality. Before enabling publication, run a
full sandbox bundle and a documentary qualification on an isolated volume.
Measure memory, elapsed time, Tamil speech agreement, source accuracy, model
context, moderation false negatives and platform delivery. Local generation
cannot by itself prove copyright clearance or factual truth.
