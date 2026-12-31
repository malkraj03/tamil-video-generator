# Tamil Video Generator - Project Rules

## Cloud studio

Use CLOUD_STUDIO.md for production. A fresh clone can run
`python3 -m unittest test_cloud_studio -q` without secrets, downloaded models
or Gemini. Open the dev container for the SDK-free studio tests. Do not
put production credentials in development environments.

## Legacy Gemini pipeline only: Build & Run

```bash
# One-time setup (Homebrew Python is externally managed, so use a venv)
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Copy .env.example -> .env and fill in GEMINI_API_KEY (required)
cp .env.example .env

# Run (always activate the venv first)
source .venv/bin/activate
python generate_once.py --skip-upload          # test YouTube pipeline only
python automation_runner.py --skip-youtube-upload --skip-instagram-upload
python automation_runner.py                    # run YouTube + Instagram end-to-end
```

> Note: on macOS use `python3` / the venv `python`. The `python` command does
> not exist by default on macOS.

## Required Environment Variables

Configure these in `.env` (auto-loaded by `config.py`; see `.env.example`):

| Variable | Source | Required |
|---|---|---|
| `GEMINI_API_KEY` | https://ai.google.dev | Yes |
| `PEXELS_API_KEY` | https://www.pexels.com/api/ | Recommended (images fallback to gradients without it) |
| `YOUTUBE_CLIENT_ID` | Google Cloud Console | For upload |
| `YOUTUBE_CLIENT_SECRET` | Google Cloud Console | For upload |
| `YOUTUBE_REFRESH_TOKEN` | `python auth_setup.py` | For upload |
| `INSTAGRAM_IG_USER_ID` | Meta / Instagram professional account | For Instagram reel upload |
| `INSTAGRAM_ACCESS_TOKEN` | Meta Graph API long-lived token | For Instagram reel upload |
| `TTS_VOICE` | friendly name or edge-tts ID | Optional (default `male_in` = `ta-IN-ValluvarNeural`) |

## Pipeline Architecture

```
YouTube long-form:
gemini_engine        -> topic + script + metadata
trend_research       -> free YouTube search-demand hints
screenplay_engine    -> scene breakdown
visual_engine        -> Pexels stock images + stock videos per scene
tts_engine           -> edge-tts per-sentence audio
video_engine         -> moviepy composition (subtitles, music, transitions)
shorts_engine        -> vertical YouTube Short from opening hook
thumbnail_engine     -> 1280x720 thumbnail
quality_control      -> pre-publish checks
generate_once.py     -> YouTube orchestrator
youtube_uploader.py  -> YouTube Data API upload

Instagram series:
instagram_story_engine -> 10-20 part emotional/revenge/success arc + daily next part
instagram_reel_engine  -> 1080x1920 reel rendering with motion visuals + subtitles
instagram_uploader.py  -> Meta Graph API resumable reel upload
automation_runner.py   -> single daily runner for both platforms
```

## Key Files

- `config.py` — all settings, paths, env vars
- `generate_once.py` — main entry point (CI/CD)
- `gemini_engine.py` — AI content generation
- `tts_engine.py` — Tamil TTS (edge-tts)
- `video_engine.py` — video composition
- `youtube_uploader.py` — YouTube upload (kept from original)

## Testing

Run locally with `--skip-upload` to verify video generation without uploading.
Check `videos/` for output MP4 and `thumbnails/` for thumbnail JPG.

## GitHub Actions Secrets

Add these in repo Settings > Secrets > Actions:
- `GEMINI_API_KEY`
- `PEXELS_API_KEY`
- `YOUTUBE_CLIENT_ID`
- `YOUTUBE_CLIENT_SECRET`
- `YOUTUBE_REFRESH_TOKEN`
- `INSTAGRAM_IG_USER_ID`
- `INSTAGRAM_ACCESS_TOKEN`

Optional repo Variables (Settings > Variables > Actions):
- `CHANNEL_NAME`
- `CHANNEL_HANDLE`
