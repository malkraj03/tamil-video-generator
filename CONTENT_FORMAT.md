# Conversational Tamil-English motion videos

Scheduled production uses `config.py` for duration and review thresholds.
`daily_cycle.py` selects the formats and cadence; see `ZERO_BUDGET.md` for flags.
Documentaries target 7 minutes with a hard 6–10 minute output range, including the
intro/outro. Narration uses Tamil script plus natural English phrases, without
repeating each sentence in both languages. Original scripts prioritize fun facts,
ancient stories and supported trends. Legends and uncertain claims must be marked.
Generation prompts are not fact checking; factual claims still need editorial review.

Shorts run 35–60 seconds, with a separately measured 1–2 second hook, 5–8
scenes and a supported factual payoff. The first frame carries the hook's
visual question. Longer scenes alternate framing and timed text over moving
footage without adding pauses or interrupting the narration.

Reels run 45–75 seconds. New fictional seasons span 8–10 episodes. Each episode
has a dilemma, an emotional choice, a planted clue, an earned reversal and a complete
ending that opens the next question. Overlong episodes are rejected rather than
cutting off the twist. Existing series continuity is preserved.

Timed Tamil-English captions transcribed from the recorded narration are
burned into the picture. `.ta.srt` and translated `.en.srt` files accompany
the export. Captions preserve recorded pauses; this is phrase-level timing,
not a word-level alignment guarantee.

## Motion sources

Every narrated shot requires a decodable video clip. The pipeline stops before TTS
when coverage is incomplete. It does not substitute gradients or pan/zoom images
for missing footage. Stock footage remains illustrative, not a promise of continuous
AI-generated actors or lip-synced character performance.

Configure `PEXELS_API_KEY` or `PIXABAY_API_KEY` locally and in Actions secrets.
Pixabay key instructions: https://pixabay.com/api/docs/ .
Provider availability, clip relevance and license terms still require attention.

Alternatively, place owned/licensed MP4 clips under `stock_videos/` and create
`stock_videos/library.json`:

```json
[
  {
    "file": "mechanic-repair.mp4",
    "tags": ["mechanic", "repairing", "engine", "hands"],
    "source": "Your original recording or source page URL",
    "license": "Owned footage or exact commercial-use license"
  }
]
```

At least two query words must match the tags. Metadata is not proof of rights:
only list footage you may publish commercially. No automatic source-logo removal
is applied. Pixabay downloads save a source/creator/license sidecar for review.

## Voice

The default is `TTS_PROVIDER=gemini`, using the existing `GEMINI_API_KEY`.
`GEMINI_TTS_MODEL` defaults to `gemini-3.8-flash-tts`;
`GEMINI_TTS_VOICE` and `INSTAGRAM_GEMINI_TTS_VOICE` default to `auto`.
Automatic selection uses the three approved audition profiles:

- Charon with conversational facts delivery for history, science, technology,
  engineering, space and mysteries.
- Sulafat with warm facts delivery for fun facts, psychology, trends and surprises.
- Sulafat with understated emotional delivery for serialized fictional stories.

The category determines the profile; if unavailable, topic keywords provide a
fallback, with warm facts as the default. This selection needs no model request.
One narrator stays consistent throughout each video; hook, explanation and
closing delivery still vary. Story episodes keep the same narrator across the
series. Set either voice variable to `Sulafat` or `Charon` to override casting.
The chosen YouTube profile is logged and saved in the draft checkpoint.

Facts and story narration use distinct delivery metadata, never stage directions
inside the spoken transcript. Up to 220 words of a chapter are synthesized together
to avoid resetting prosody at every shot and reduce daily speech requests. Reels
split at speaker changes and the chapter word limit. Original
motion shots remain, with their durations distributed by source word count within
the continuous narration. This approximates shot timing only.
Cached WAV speech is keyed by transcript, model,
voice and delivery instructions; pause timing and English captions remain shared.

Run `python voice_audition.py` for Sulafat/Charon facts samples and a Sulafat
emotional-story sample. These are synthetic voices: judge pronunciation and
naturalness by listening. Voice realism is subjective; no human-performance claim
is made. Quota/access depend on your account. A provider failure stops the run
instead of silently using a lower-quality voice. `TTS_PROVIDER=edge` explicitly
restores the previous engine (`TTS_VOICE` / `INSTAGRAM_TTS_VOICE`).

## Verification

Run `.venv/bin/python -m unittest test_render_contracts -v` for timeline,
caption validation, missing-motion and corrupted-footage checks.
Then run `python automation_runner.py --skip-youtube-upload --skip-instagram-upload`
once a footage source is configured. These changes do not guarantee monetization
or establish that the remote daily scheduler has deployed them.

If narration fails after preparation, resume the saved YouTube draft with
`python generate_once.py --skip-upload --resume-draft temp/RUN_ID_draft.json`.
This reuses the script and footage, and valid cached speech for the selected voice.
Completed renders save a `temp/RUN_ID_render.json` manifest with exact metadata
and artifact paths. Instagram keeps its pending episode in series state until
successful publishing, so provider retries do not rewrite the same episode.

To publish an already validated render without regenerating it, use
`python publish_prepared.py --youtube-manifest temp/RUN_ID_render.json` or
`python publish_prepared.py --instagram-manifest videos/instagram_reel_RUN_ID.json`.
Publishing receipts retain artifact hashes and platform IDs. An upload with no
confirmed outcome is blocked from blind retries until reconciled.
If Meta rejects resumable binary transfer, its hosted-video flow is supported by
`--instagram-video-url https://YOUR_HOST/reel.mp4`. That URL must serve the exact
rendered reel until processing completes. Temporary tunnels used for local
validation do not configure hosting for unattended scheduled runs.

## Original 3D explainer prototype

`animated_explainer.py` creates an original refrigerator mechanism explainer:
one consistent 3D object, an opening door, a cutaway, moving refrigerant markers,
component close-ups, English captions and an approved content-selected narrator.
The reference reel's footage, models and script are not reused.

```bash
npm install --prefix animation
animation/node_modules/.bin/playwright install chromium
python animated_explainer.py --prepare-only
node animation/render.mjs --serve --port 8766
# Render with narration at final portrait resolution:
python animated_explainer.py --width 1080 --height 1920 --fps 30
```

Outputs are `videos/fridge_3d_preview.mp4`, its English SRT and audio measurements.
The renderer records deterministic frames rather than capturing a real-time
playback, so a slow computer does not drop animation frames. It renders locally
and does not publish anything. Node.js, Chromium and FFmpeg are required.

This is a subject-specific prototype, separate from the daily stock-video runner.
Other subjects need their own reviewed geometry, actions and factual storyboard;
this template must not be reused as if it could illustrate arbitrary topics.
Animated emotional stories also need consistent character models and performance.
Caption timing is approximate and weighted by each narration beat, not forced
word alignment. The refrigerator is a simplified explanatory model, not a
construction guide or an exact representation of every appliance.

## Two separate animated formats

The selected direction includes both educational explainers and serialized fiction.
They share the deterministic exporter, narration profiles and English-caption
presentation, while using different scene builders.

- **Explainers:** original mechanism geometry, flow markers and component close-ups.
- **Stories:** a consistent Kamala/Kadhir cast, expressions, blinking, articulated arms,
  original sets and props, and directed actions that follow the episode's plot.

The first story prototype preserves the existing first episode and its complete
cliffhanger. Its reviewed narrative fingerprint prevents unrelated episodes from
being paired with these particular scenes.

```bash
python animated_story.py --episode-manifest videos/instagram_reel_RUN_ID.json --prepare-only
node animation/render.mjs --serve --manifest temp/story_3d_storyboard.json --port 8768
python animated_story.py --episode-manifest videos/instagram_reel_RUN_ID.json
```

The story output is `videos/story_3d_preview.mp4` with an English SRT and measured
audio report. The characters use stylized narrated acting, not phoneme lip sync.
Rendering a preview does not consume a series part. Standalone Instagram
explainer manifests use `"format": "explainer"` and do not advance fiction state.

These are the first two directed templates, not an arbitrary-topic 3D generator.
For a quick motion check, render just one transition from a prepared storyboard:

```bash
node animation/render.mjs --manifest temp/story_3d_storyboard.json --start 24 --end 32 --output temp/pickup_sample.mp4
```

The range uses seconds on the original timeline (start inclusive, end exclusive).
This command renders picture only. Camera moves and gestures use absolute story
time, so a sample does not restart the animation. Offline exports blend two
3D samples per frame for motion blur; labels and captions remain sharp.

Additional subjects and episodes still need suitable reviewed scenes before
unattended daily publishing can meet this visual standard. Neither renderer
silently substitutes stock footage for unsupported 3D scenes.

**Side B** is a standalone short-fiction look and sound study set at a Tamil
radio repair bench. Its camera follows one cassette from the deck to the handwritten
reverse label. `python tape_story_preview.py` uses the story voice; the explicit
`--sound-study` option instead renders original tape sounds and a lullaby motif
with English text for visual review. Neither mode advances the current series,
publishes, or replaces the scheduled reel renderer.

**One channel, two promises.** Original Tamil fiction can share the same Instagram
profile and YouTube Shorts channel with real-world explainers. For a combined
episode, plant a visible question in the story, finish its emotional beat, then
cut to an explicit fact segment. Show a mechanism or consequence and cite a
source for the factual claim in both descriptions. Never use fictional testimony
as evidence. Standalone fiction and standalone facts remain valid formats.

`python story_fact_short.py --sound-study` appends a reviewed magnetic-recording
diagram to the matching Side B sound study. It produces one vertical MP4 for both
destinations, not two separately generated stories, plus an English SRT and a JSON
with platform-specific copy. For speech, render `tape_story_preview.py` and then
`story_fact_short.py` without the flag. These are local pilot commands, not uploads.
