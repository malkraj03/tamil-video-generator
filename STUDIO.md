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
15:30 IST -> daily_cycle: A (Reel + separate Short), B (documentary if enabled)
  -> fiction: new season bible -> continuity-aware episode
  -> factual: discovery -> retrieved pages -> evidence selection -> script
  -> shot direction + motion preflight -> independent editorial + safety veto
  -> expressive TTS -> blind ASR -> exact normalized speech -> bilingual SRT
  -> Skia / licensed footage -> measured cuts, score, effects -> FFmpeg master
  -> decode, levels, geometry, sync -> full AV review -> visual SEO + audit
  -> persistent manifest -> recheck exact files -> receipt-protected delivery
  -> platform IDs -> optional seven-day feedback -> future creative prompts
```

## Repository audit and migration boundary

| Area | Legacy coupling | Studio decision |
|---|---|---|
| `gemini_engine`, `instagram_story_engine` | SDK client, topic and season prompts, grounded search, reference selection, chapter writing, shot queries, metadata | Reuse business logic; early local dispatch, no Google Search or SDK client. Factual Shorts ask for a new subject, then a question supported by retrieved passages. Exclude breaking-news claims without current evidence. |
| `first_season`, `pilot_handoff`, `pilot_motion`, `automation_runner`, `vertical_motion` | Fixed initial season, pilot asset and optional reviewed camera directions | Fresh local state creates a generative season. No import of past pending copies. Preserve old readers, fixture artwork, offline auditions and tests. Both Actions workflows omit pilot inputs. |
| `fact_short`, `generate_once`, `screenplay_engine`, `editorial_review` | Direct and indirect creative model calls, scorecard, revision budget | Independent selection and review routes. Up to two copy revisions for verticals, one for long. Distinct chapters, footage and measured runtime for long form, not a montage of Shorts. |
| `natural_speech`, `tts_engine`, `caption_engine`, `speech_verification` | Gemini interactions, audio parts, fallback voices, Lite captioning | Local fixed speaker mapping, lossless speech cache, local recognition, word/timing validation, translation only after alignment. Legacy casting names are stable slot labels, not Google voices. No Edge/cloud fallback. |
| `visual_engine`, `illustration`, `instagram_reel_engine`, `video_engine`, `animation/` | Directed drawing language, stock provenance, pilot-specific rigs, scoring | Preserve procedural scenes, preflight motion and audio-driven cuts. Repair invalid individual motion objects before approval. Optional chapter dip, timed reveal pause and existing speech ducking. Stock motion needed for long films. No new paid image service or universal 3D generator. |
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

## One-time installation

1. Use one dedicated, restricted Linux Actions runner labelled `tamil-studio`.
   Never route untrusted PR jobs to this runner. For public repositories use
   a restricted runner group in an appropriate private deployment environment.
   Protect the default branch. Use an encrypted persistent volume **outside**
   the checkout. Create an empty `.studio-volume` marker there and ensure
   exclusive access and backups. The marker prevents accidental runner reset.
   No automatic import from the old `automation-state` branch: reconcile active
   uploads, series and unsent inventory before cutover.
2. Install FFmpeg/ffprobe, Tamil Noto fonts, Skia system dependencies, Python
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

5. For long form provide `PEXELS_API_KEY` or `PIXABAY_API_KEY` as a secret
   on an unbilled account, or a licensed local footage library. Enable
   `STUDIO_LONG=true` for alternating bundles. A daily slot is 15:30 IST;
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

Local factual Shorts and documentaries also require an editor check for each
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
