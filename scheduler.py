"""
Scheduler - Orchestrates the entire video generation and publishing pipeline
Runs twice daily at specified times
"""

import json
import logging
import time
from pathlib import Path
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from automation_runner import run_daily
from config import AUTOMATION_TIME_IST, AUTOMATION_TIMEZONE

logger = logging.getLogger(__name__)


class VideoGenerationScheduler:
    """Orchestrates video generation and publishing"""

    def __init__(self, config_file: str = "config.json"):
        self.config = self._load_config(config_file)
        self.scheduler = BackgroundScheduler(timezone=self.config["timezone"])
        self._running = False
        self._last_result = None
        self._create_directories()
        self._schedule_jobs()

    def _load_config(self, config_file: str) -> dict:
        defaults = {
            "video_resolution": "1920x1080",
            "video_fps": 30,
            "schedule_times": [AUTOMATION_TIME_IST],
            "timezone": AUTOMATION_TIMEZONE,
            "skip_youtube": False,
            "skip_youtube_upload": False,
            "skip_instagram": False,
            "skip_instagram_upload": False,
        }
        try:
            if Path(config_file).exists():
                with open(config_file, "r") as f:
                    loaded = json.load(f)
                defaults.update({k: v for k, v in loaded.items() if v is not None})
        except Exception as e:
            logger.warning(f"Error loading config file: {e}")
        return defaults

    def _create_directories(self):
        for directory in ["audio_output", "videos", "images", "stock_videos", "thumbnails", "temp", "state"]:
            Path(directory).mkdir(exist_ok=True)

    def _schedule_jobs(self):
        self.scheduler.remove_all_jobs()
        for schedule_time in self.config["schedule_times"]:
            hour, minute = map(int, schedule_time.split(":"))
            self.scheduler.add_job(
                self._run_job,
                CronTrigger(hour=hour, minute=minute, timezone=self.config["timezone"]),
                id=f"automation_{hour:02d}_{minute:02d}",
                name=f"Daily automation at {schedule_time}",
                replace_existing=True,
                coalesce=True,
                max_instances=1,
                misfire_grace_time=3600,
            )
            logger.info(f"Scheduled daily automation at {schedule_time} ({self.config['timezone']})")

    def _run_job(self):
        if self._running:
            logger.warning("Previous automation run is still active; skipping overlapping run")
            return {"success": False, "error": "run already in progress"}
        self._running = True
        try:
            self._last_result = self.generate_and_publish_video()
            return self._last_result
        finally:
            self._running = False

    def start(self):
        try:
            logger.info("Starting unified automation scheduler")
            if not self.scheduler.running:
                self.scheduler.start()
            logger.info("Scheduler started successfully")
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                self.stop()
        except Exception as e:
            logger.error(f"Error starting scheduler: {e}")
            raise

    def stop(self):
        try:
            logger.info("Stopping scheduler")
            if self.scheduler.running:
                self.scheduler.shutdown(wait=False)
            logger.info("Scheduler stopped")
        except Exception as e:
            logger.error(f"Error stopping scheduler: {e}")

    def generate_and_publish_video(self):
        try:
            logger.info("=" * 80)
            logger.info("Starting unified YouTube + Instagram automation pipeline")
            logger.info("=" * 80)
            result = run_daily(
                skip_youtube=self.config.get("skip_youtube", False),
                skip_youtube_upload=self.config.get("skip_youtube_upload", False),
                skip_instagram=self.config.get("skip_instagram", False),
                skip_instagram_upload=self.config.get("skip_instagram_upload", False),
                resolution=self.config.get("video_resolution", "1920x1080"),
                fps=int(self.config.get("video_fps", 30)),
            )
            if result.get("success"):
                logger.info("Unified automation pipeline completed successfully")
            else:
                logger.error(f"Unified automation pipeline completed with errors: {result}")
            return result
        except Exception as e:
            logger.error(f"Error in unified automation pipeline: {e}", exc_info=True)
            return {"success": False, "error": str(e)}

    def generate_video_manual(self) -> Optional[dict]:
        return self.generate_and_publish_video()

    def get_scheduled_jobs(self) -> list:
        jobs = []
        for job in self.scheduler.get_jobs():
            jobs.append({
                "id": job.id,
                "name": job.name,
                "next_run_time": str(getattr(job, "next_run_time", None)),
            })
        return jobs


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    scheduler = VideoGenerationScheduler()
    logger.info("Generating test run...")
    result = scheduler.generate_video_manual()
    logger.info(f"Result: {result}")
