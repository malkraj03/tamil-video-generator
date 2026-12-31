# Tamil Video Generator

**Only GitHub, Hugging Face and Supabase?** Start with the
[Tamil speech integration test](CLOUD_STUDIO.md#three-account-speech-test).
This checks the narration pipeline, not live delivery. No cluster is needed.

**Optional [Cloud studio](CLOUD_STUDIO.md) deployment.** GitHub-hosted Actions controls
disposable cloud workers. State and models stay in cloud storage, not on a
developer laptop. Open a fresh clone in a dev container or run
`python3 -m unittest test_cloud_studio -q` with Python 3.12. No credentials
or model downloads are needed for the controller tests.

**Migration:** Set the repository variable `STUDIO_MODE` explicitly.
`cloud` selects the cloud workflow, `local` selects the optional
[self-hosted worker](STUDIO.md), `legacy` retains the old Gemini workflow.
Unset or unknown values pause generation, including previously implicit
legacy schedules. No cloud infrastructure or publishing is enabled by cloning.

## Legacy hosted installation (`STUDIO_MODE=legacy` only)

GitHub Actions checks the schedule daily at **15:30 Asia/Kolkata**.
The default `PHASE_1` produces and publishes **one Instagram Reel and one
YouTube Short every other day**, with at least 48 hours between starts.
Long-form documentaries are paused by default. This is an orchestration target
time, not a guaranteed public release time. Pushing code runs a names-only
credential check, **not** a public upload. Manual dispatch defaults to dry-run.

Use one GitHub Actions variable per format: `ENABLE_INSTAGRAM_REELS` and
`ENABLE_YOUTUBE_SHORTS` default to true; `ENABLE_YOUTUBE_LONG_VIDEO` defaults
to false. Explicit switches override the legacy mode. No cadence change is
needed to add documentaries. The switches select formats, not permission to
publish: live runs require `ENABLE_VALIDATED_PRODUCTION=true`, same-revision
staging and approved media. Generation also needs a verified quota observation.
See [activation and recovery instructions](ZERO_BUDGET.md).

**Production needs no local machine.** Your computer can be switched off.
Stop `cloudflared` and the local HTTP server if you used them only for this
project. The scheduled path uses GitHub-hosted runners, repository secrets,
encrypted state, Actions artifacts and provider APIs. Browser OAuth and `.env`
are local development conveniences, not production fallbacks.

**Model fallback window:** The Actions variable `MODEL_FALLBACK_DAYS` defaults
to `2` (allowed `0`-`7`; `0` disables persistence). Text and narration keep
separate preferences on the encrypted state branch. After a fallback returns
usable speech or a text response, the next request tries that route first;
cache hits never renew the window. After expiry the primary is first again.
If the preferred route fails earlier, the remaining routes can still run.
The text response still has to pass the existing editorial checks.

**Other pipeline switches:** `PIPELINE_FALLBACK_DAYS` defaults to `2` in
Actions. Set it to `1`-`7` to change the hold time, or `0` for immediate
failover without retaining preferences. Each stage has its own encrypted
preference and returns to its normal order at expiry:

| Stage | Alternative when the normal path fails |
| --- | --- |
| Stock footage | Other configured footage API. An empty search alone does not mark a provider unhealthy. Without a second key there is no second network provider. |
| English subtitles | Next configured translation model; only remember it after validating every translated entry in order. |
| Long-form motion shots | Retry the shot with a single decoder/encoder thread, retaining dimensions, frame count, captions, encoder preset and CRF. A killed runner cannot retry in-process. |
| Background score / Reel cover | Mix the same voice and mood score with a quieter fixed music level if ducking fails; hold the render if neither mix succeeds. For a cover, select a real frame from the validated vertical master. These are independent switches. |
| Vertical content | Retry the missing platform's own format. Old, already frozen shared bundles retain their original receipt mapping. |
| Instagram staging | Use the verified HTTPS artifact when configured bucket staging fails, before calling Meta. |

Not every error should switch routes. Discovery already tolerates missing trend
signals, metadata can use episode details, and a frozen delivery can resume
from receipts. Failed media validation, missing state or an ambiguous
publication must not be bypassed. Mail transport uncertainty must not cause a
second email. These guardrails are independent of both fallback-day settings.

**No-billing schedule:** Production is held pending a successful controlled
staging run of the same commit. See [zero-budget operations](ZERO_BUDGET.md).
Both dry runs and production use `FREE_TIER_ONLY=true`.
Keep the Gemini key on an **unbilled Free tier project**; code cannot verify
your billing agreement or prevent charges if you switch to a paid project.
Creative writing and final review use the original Flash model, with no
unbenchmarked creative fallback. Lite handles structured work. Speech stays
on the approved primary model and voice; cache hits do not consume requests.
Limits and remaining capacity require a current project-specific observation.
Google's project-wide daily limits still apply across workers and dry runs.
Use separate dedicated staging and production projects, one per environment.
Do not rotate keys or switch projects to circumvent quotas.

The scheduled workflow does not authenticate to Cloud TTS, use an S3 bucket,
or call Gemini's Search grounding tool. Evergreen claims require retrieved
evidence; a time-sensitive lead without current verification is skipped in
favour of a different subject. No voice or release quality gate is disabled.
Free capacity may not support all three formats every day. Keep GitHub Actions
and artifact storage within your included allowance and **block paid overages**
in the account's billing settings. Use Gmail or an unbilled plan for alerts.
This policy does not apply to separately deployed legacy Cloud Run services.

There is only **one daily scheduler check**. Off-days skip generation, speech
and uploads. Phase 1 uses existing approved items before generating replacements
and does not pre-generate extra inventory. An unfinished cycle keeps its ID
and retries only missing destinations at the next eligible execution.
The public series cursor advances only on a confirmed Meta ID. The schedule cannot
override an exhausted provider quota, revoked credential, unavailable
runner, expired required artifact or ambiguous upload receipt. Such cases
remain visible rather than silently publishing incomplete or duplicate work.

**Failure emails:** Set repository secrets `ALERT_GMAIL_ADDRESS` (your
monitoring Gmail inbox) and `ALERT_GMAIL_APP_PASSWORD` (a Google App Password
for that same account, not your normal password). Enable Google 2-Step
Verification to create an App Password if your account supports it. On a failed
scheduled or manual **production** run, a separate job emails that inbox with
the failed stage and a link to the run attempt. Push checks, dry runs, skipped
jobs and successful deliveries do not send mail. Missing mail credentials or an
SMTP rejection fail the notification job visibly without retrying publication.
The notifier tries TLS port 465 first and can switch to STARTTLS on 587 if
disconnected before submission. It never sends credentials in clear text or
replays a message whose acceptance is uncertain.
This monitors runs that start; it cannot alert from an Actions-wide outage.

If Gmail disconnects during authentication on both ports, you can avoid SMTP.
In Resend authorize a sender and create a sending-only API key. Add the key
as the repository **secret** `ALERT_RESEND_API_KEY` and the authorized sender
address as the Actions **variable** `ALERT_RESEND_FROM`. On the free-only
schedule, set `RESEND_FREE_PLAN_CONFIRMED=true` only after confirming the
Resend account is on a free plan. Otherwise Gmail is used. Keep
`ALERT_GMAIL_ADDRESS` as the recipient. When the API key is present, the job
uses HTTPS instead of Gmail login and never falls back to a second send. This
route does not require a Gmail App Password.

**60-day inactivity protection:** GitHub can disable scheduled workflows in
public repos after 60 days without repository activity. A separate **Publishing
schedule health** job runs every Monday at 03:17 UTC. After 35 days without a
default-branch commit, it records the latest scheduled delivery status in
`.github/schedule-health.txt` and pushes that one file, without rendering or
publishing. Allow `GITHUB_TOKEN` to write contents and ensure branch rules allow
the health commit. A failed push fails the health job visibly. The job can also
re-enable the publishing workflow when its state is `disabled_inactivity`;
it never overrides a manual disable.
Any new default-branch SHA, including a health commit, requires staging again.
Live generation is held before a slot is claimed if proof is missing.

If **both** schedules are already disabled, no in-repo cron can revive them.
Use the GitHub Actions UI to re-enable the health workflow, or run this from
an independent weekly cron on an always-on machine with `gh` authenticated
for this repo (Actions read/write; no media credentials needed):
```bash
bash scripts/check-schedule.sh malkraj03/tamil-video-generator --repair
```
Use `--check` for a read-only check. Repair only enables future triggers; it
doesn't replay missed publications. [GitHub's inactivity rule](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows).

**Production setup:** enable Actions, allow the workflow to write its
`automation-state` branch, and configure these repository secrets:
`GEMINI_API_KEY`, either `PIXABAY_API_KEY` or `PEXELS_API_KEY`,
`YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`,
`INSTAGRAM_IG_USER_ID`, `INSTAGRAM_ACCESS_TOKEN`. Configure them in GitHub,
not in committed `.env` files. A successful credential presence check does
not establish quota, validity or platform permissions.

The first directed season, **The Third Bell**, has eight linked parts. The
original bible and first shooting script live in `first_season.py`. An active
older season finishes first. Each subsequent episode receives the season bible
and the preceding approved or published handoff from encrypted state.
Daily delivery artifacts include the production sheets. Detailed camera, cast
and sound directions are creative assets, not a claim that a generative video
service has executed them. The installed renderer uses narrated illustrative
motion footage, a scored mix and editor-composited captions. Free-tier fact
production uses retrieved references rather than paid Search grounding;
missing evidence blocks that factual output, not the fictional production.

**Export release check:** New scheduled bundles review the actual finished MP4
after cover selection. Stereo AAC must be 48 kHz, -16 to -14 LUFS integrated
and at or below -1 dBTP. Full decode and TV/mobile mono bandwidth simulations
are technical checks, not physical listening sessions. Gemini Files receives
the complete export for an audiovisual review, then the temporary remote file
is deleted. Every one of 12 categories must score at least 9 and there must
be no reported defect. No response or unavailable quota means no approval.
The archived review is bound to the final MP4's SHA-256. Existing frozen
bundles retain their historical delivery contract. Provider sampling and a
model score cannot prove every frame or spoken syllable is correct.

New productions transcribe each recorded narration chapter before composition.
Burned-in captions use the timed Tamil/English speech; English translation
is a separate SRT. Mismatched speech can receive one chapter pickup, not
a silent substitution from the script. Long-form uses UHD only if every
source has sufficient pixel dimensions for the crop. This cannot establish
whether the stock provider upscaled its original. Stock does not guarantee
recurring actors; identity drift is a reason to reject a finished episode.

**Post-render SEO:** New scheduled delivery bundles contain `long.seo.json`,
`short.seo.json` and `vertical.seo.json`. Each is generated after audiovisual
approval from the speech-derived SRT, frame samples, review observations and
production evidence. New releases verify the saved metadata hash and upload
fields before publication. Previously frozen releases keep their original
copy on recovery. Direct reviewed uploads save a sibling `.seo.json`.

YouTube uploads use the recommended title, public description, search tags
and category. Reels use their own caption and up to five hashtags. Thumbnail
and cover concepts, pinned comments, alt text, playlist and end-screen ideas
are **recommendations**, not additional platform writes. The rendered cover is
not replaced by an unreviewed SEO concept. Grounded references can be carried
over; the writer cannot insert arbitrary links. Episode navigation uses the
series identity and part number, not guessed permalinks.

Search provenance distinguishes observed autocomplete from editorial suggestions.
Google Trends India is consulted for current topics; the optional read-only
`YOUTUBE_DATA_API_KEY` enables one YouTube search for comparison titles per
package and consumes Data API quota. Neither is required to invent an answer
when data is absent. No Instagram demand or search volume is estimated.
Platform references: [YouTube chapters](https://support.google.com/youtube/answer/9884579),
[hashtag rules](https://support.google.com/youtube/answer/6390658),
[YouTube tag guidance](https://support.google.com/youtube/answer/57407),
and [Instagram Creators' five-hashtag announcement](https://www.threads.com/@creators/post/DSalXGPCWM4).

For post-publication analysis, `python seo_performance.py snapshots.json`
reads exported measurements, without requesting broader OAuth permissions or
editing posts. Supply `{"current": {...}, "history": [...]}` with `media_id`,
`platform` (`YouTube` or `Instagram`), `content_type`, `category`, `window_days`
and `metrics` for each row. Use the first N days from publication consistently.
CTR and optional `opening_retention_percent` use percentage points; use the
same opening timestamp across peers. Watch duration uses seconds. Missing metrics
remain unknown. Recommendations require at least seven days and three other
videos of the same platform, format, category and observation window.

**Editorial release check:** Before fetching footage or synthesizing speech,
the documentary, facts Short and fiction episode receive separate scores for
hook, originality, retention, spoken language, entertainment/emotion, accuracy,
continuity, feasibility, speakability and ending. Every score must be at least
8.5/10, with no unsupported claims or mandatory fixes. One changed draft can
be submitted for a fresh review. This is a model assessment against the supplied
evidence, not independent historical verification or a listening test. Media QC
still runs separately. For a worked shooting draft, see [the Thanjavur
documentary](DOCUMENTARY_PILOT.md).

**YouTube Shorts:** The release date selects one of 12 rotating knowledge
categories. A failed editorial lead can move once to the next category.
Shorts must have 5–8 planned shots, a 1–2 second opening beat and a measured
35–60 second narration. `short-production.json` records the alternatives,
selected voiceover, scene plan, evidence and rendered shot timings. Generated
camera moves and sound cues are production directions; licensed stock footage
is not a custom animation. See [a worked 44-second pilot](SHORTS_PILOT.md).

**Instagram:** on Actions, Meta fetches the verified Reel over HTTPS. Without a
staging bucket, the workflow stages the raw MP4 as a one-day Actions artifact,
resolves a fresh signed download URL, and checks it serves MP4 bytes rather
than a ZIP before delivery. The GitHub token is not sent to Meta. If staging
fails, the Reel stays pending instead of repeating a rejected binary upload.
For a separate deployment outside free-only mode, set `REEL_STAGING_BUCKET`,
optionally `REEL_STAGING_ENDPOINT` (HTTPS), and `REEL_STAGING_REGION` as
Actions variables; set `REEL_STAGING_ACCESS_KEY` and `REEL_STAGING_SECRET_KEY`
as secrets. Use a private S3-compatible bucket with read/write access to
`reels/` and a lifecycle rule to expire staged objects after a day. The worker
then supplies Meta a one-hour signed URL; no tunnel or public bucket required.

**Recovery:** a non-overlapping workflow freezes media and subtitles as a
14-day Actions artifact before the first upload. It checkpoints the pending
artifact and platform IDs to an encrypted state branch. The next run resumes
that artifact, skips confirmed IDs and retries pre-publication Instagram
ingestion. Uncertain publication outcomes stop for reconciliation instead
of risking duplicate posts. Keep the encryption key stable: configure
`STATE_ENCRYPTION_KEY` before first use, or the YouTube client secret supplies
the key. Rotating the active key requires re-encrypting state first. A new
cloud installation with no previous series state starts a new series. Do not
run a second local publishing scheduler for the same accounts.

Local no-upload checks (Python 3.12, FFmpeg, Node 22):
```bash
python -m unittest test_render_contracts test_daily_delivery
npm ci --prefix animation
animation/node_modules/.bin/playwright install chromium
python daily_delivery.py prepare
```

## Legacy CLI

The following sections describe the older local entrypoints, not the production schedule.

## Features

✅ **Automated Content Generation**
- Tamil history and fun facts database
- Intelligent content selection for target duration
- Automatic script generation

✅ **Audio Generation**
- Tamil text-to-speech (TTS) narration
- Multiple sentence processing for better quality
- Background music support

✅ **Video Creation**
- Mixed video styles (slideshow, documentary, animation)
- Free stock images from Unsplash
- Professional transitions and effects
- 1080p resolution at 30fps

✅ **YouTube Integration**
- Automated video upload
- Metadata and tags management
- Scheduled publishing
- Playlist management

✅ **Scheduling & Automation**
- Twice-daily video generation (configurable times)
- Background scheduler
- Error handling and retries

✅ **Database & Tracking**
- SQLite database for video metadata
- Publishing history
- Statistics tracking
- File cleanup

## System Requirements

- Python 3.10+
- FFmpeg
- ImageMagick
- 4GB RAM minimum
- 50GB disk space (for videos)
- Internet connection

## Installation

### Option 1: Local Installation

1. **Clone/Download the project**
```bash
cd tamil_video_generator
```

2. **Create virtual environment**
```bash
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. **Install dependencies**
```bash
pip install -r requirements.txt
```

4. **Install system dependencies**

**macOS:**
```bash
brew install ffmpeg imagemagick
```

**Ubuntu/Debian:**
```bash
sudo apt-get install ffmpeg imagemagick libsm6 libxext6 libxrender-dev
```

**Windows:**
- Download FFmpeg from https://ffmpeg.org/download.html
- Download ImageMagick from https://imagemagick.org/script/download.php

### Option 2: Docker Installation

```bash
docker-compose up -d
```

## YouTube Setup

### 1. Create YouTube Channel
- Go to https://www.youtube.com
- Create a new channel (if you don't have one)
- Verify your account

### 2. Get YouTube API Credentials

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project
3. Enable YouTube Data API v3
4. Create OAuth 2.0 credentials (Desktop application)
5. Download credentials as JSON
6. Save as `credentials.json` in project root

### 3. First Run Authentication
```bash
python main.py --mode generate
```
This will open a browser for YouTube authentication. Grant permissions and you're set!

## Legacy local configuration

The local commands below do not configure the scheduled Actions worker.
Do not run a second scheduler alongside it. Use [production settings](ZERO_BUDGET.md)
and the [media contract](CONTENT_FORMAT.md) for the current application.

## Usage

### Start Scheduled Generation (Twice Daily)
```bash
python main.py --mode start
```

### Generate Video Immediately (Testing)
```bash
python main.py --mode generate
```

### View Status
```bash
python main.py --mode status
```

### View Recent Videos
```bash
python main.py --mode videos --limit 10
```

### Clean Up Old Files
```bash
python main.py --mode cleanup --days 30
```

## Project Structure

```
tamil_video_generator/
├── main.py                 # Main application entry point
├── scheduler.py            # Video generation scheduler
├── content_generator.py    # Tamil content generation
├── tts_generator.py        # Text-to-speech for Tamil
├── video_creator.py        # Video creation pipeline
├── youtube_uploader.py     # YouTube API integration
├── database.py             # SQLite database management
├── config.json             # Configuration file
├── requirements.txt        # Python dependencies
├── Dockerfile              # Docker configuration
├── docker-compose.yml      # Docker Compose setup
├── audio_output/           # Generated audio files
├── videos/                 # Generated videos
└── videos.db              # SQLite database
```

## How It Works

### Daily Pipeline (Runs Twice)

1. **Content Generation** (5 min)
   - Selects random Tamil facts/history
   - Creates script with proper duration
   - Generates metadata and tags

2. **Audio Generation** (10-15 min)
   - Converts Tamil script to speech
   - Processes sentence by sentence
   - Combines with background music

3. **Video Creation** (20-30 min)
   - Creates mixed-style video clips
   - Fetches stock images from Unsplash
   - Adds text overlays and transitions
   - Syncs audio with video

4. **YouTube Publishing** (5-10 min)
   - Uploads to YouTube
   - Sets metadata and tags
   - Publishes to channel

5. **Database Update**
   - Records video metadata
   - Tracks publishing history
   - Stores statistics

**Total Time: ~50-70 minutes per video**

## Content Database

The system includes a database of 20+ Tamil history and culture facts:
- Ancient kingdoms (Chola, Pandya, Chera, Pallava)
- Tamil literature (Sangam, Silappatikaram, Manimakalai)
- Tamil arts and culture
- Tamil science and mathematics
- Tamil festivals and traditions

You can easily add more facts by editing `content_generator.py`.

## Free Resources Used

✅ **Text-to-Speech**: pyttsx3 (offline, free)
✅ **Stock Images**: Unsplash API (free, no attribution required)
✅ **Video Processing**: FFmpeg (free, open-source)
✅ **Image Processing**: Pillow, ImageMagick (free, open-source)
✅ **Database**: SQLite (free, built-in)
✅ **Scheduling**: APScheduler (free, open-source)

## Troubleshooting

### FFmpeg not found
```bash
# macOS
brew install ffmpeg

# Ubuntu
sudo apt-get install ffmpeg
```

### YouTube authentication fails
- Delete `token.pickle` file
- Run `python main.py --mode generate` again
- Grant permissions in browser

### Videos not generating
- Check `video_generator.log` for errors
- Ensure sufficient disk space
- Verify internet connection

### Audio quality issues
- Adjust `rate` in `tts_generator.py` (default: 150)
- Try different TTS engines
- Add background music for better quality

## Performance Optimization

For faster video generation:
- Reduce video resolution to 720p
- Lower FPS to 24
- Use smaller stock images
- Disable background music

## Scaling & Deployment

### AWS Deployment
1. Create EC2 instance (t3.medium or larger)
2. Install dependencies
3. Set up cron job for scheduling
4. Use S3 for video storage

### Google Cloud Deployment
1. Create Compute Engine instance
2. Use Cloud Scheduler for cron jobs
3. Store videos in Cloud Storage

### DigitalOcean Deployment
1. Create Droplet (2GB RAM minimum)
2. Install Docker
3. Deploy with docker-compose

## Future Enhancements

- [ ] Support for multiple languages
- [ ] AI-powered content generation
- [ ] Advanced video effects and animations
- [ ] Real-time statistics dashboard
- [ ] Thumbnail generation with AI
- [ ] Multi-channel publishing
- [ ] Comment moderation
- [ ] Analytics integration

## License

This project is provided as-is for educational and personal use.

## Support

For issues and questions:
1. Check `video_generator.log` for error details
2. Review the troubleshooting section
3. Check YouTube API documentation
4. Verify FFmpeg installation

## Contributing

Feel free to:
- Add more Tamil facts to the database
- Improve video styles and effects
- Optimize performance
- Add new features

## Disclaimer

- Ensure you have rights to publish content
- Follow YouTube's community guidelines
- Respect copyright for images and music
- Use authentic Tamil language
- Verify historical facts before publishing

---

**Created with ❤️ for Tamil content creators**

Happy video generation! 🎬📹
