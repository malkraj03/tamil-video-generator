"""Cloud contract checks: no cluster access, credentials, models or provider calls."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cloud_studio as cloud
from scripts import cloud_models


class CloudTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.output = root / "output"
        self.env = dict(GITHUB_RUN_ID="765", GITHUB_RUN_ATTEMPT="2", GITHUB_SHA="a"*40,
                        GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_OUTPUT=str(self.output),
                        RUNNER_TEMP=str(root), CLOUD_ZERO_COST_CONFIRMED="true",
                        CLOUD_RUNTIME_IMAGE="registry/runtime@sha256:"+"b"*64,
                        CLOUD_OLLAMA_IMAGE="registry/ollama@sha256:"+"c"*64,
                        CLOUD_STATE_CLAIM="state", CLOUD_MODEL_CLAIM="models", CLOUD_MODEL_SET="trial-001",
                        STUDIO_VOLUME_ID="studio-001", CLOUD_PUBLISH="true", STUDIO_POLICY="{}",
                        STUDIO_SANDBOX_SLOT="B", INSTAGRAM_ACCESS_TOKEN="private-upload",
                        GEMINI_API_KEY="never", HF_TOKEN="never", PEXELS_API_KEY="stock")

    def test_manual_dispatch_cannot_inherit_live_or_host_credentials(self):
        settings = cloud.stage_env(self.env, "prepare")
        self.assertEqual(settings["DRY_RUN"], "true")
        self.assertEqual(settings["ENABLE_SHORTS_REELS"], "false")
        self.assertEqual(settings["ENABLE_YOUTUBE_LONG_VIDEO"], "true")
        self.assertEqual(settings["COST_MODE"], "ZERO_BUDGET")
        self.assertEqual(settings["PEXELS_API_KEY"], "stock")
        self.assertFalse({"INSTAGRAM_ACCESS_TOKEN", "GEMINI_API_KEY", "HF_TOKEN"} & settings.keys())
        with self.assertRaises(ValueError):
            cloud.stage_env(dict(self.env, STUDIO_MANIFEST="a"*64), "publish")

    def test_feedback_only_uses_dedicated_credentials_on_live_daily_run(self):
        env = dict(self.env, STUDIO_INSIGHTS="true", STUDIO_INSTAGRAM_INSIGHTS_TOKEN="insights",
                   STUDIO_ANALYTICS_REFRESH_TOKEN="metrics", YOUTUBE_REFRESH_TOKEN="upload")
        with self.assertRaises(ValueError):
            cloud.stage_env(env, "feedback")
        env["GITHUB_EVENT_NAME"] = "schedule"
        for field, value in (("CLOUD_RECOVERY", "true"), ("CLOUD_PUBLISH", "false"),
                             ("STUDIO_INSIGHTS", "false")):
            with self.assertRaises(ValueError):
                cloud.stage_env({**env, field: value}, "feedback")
        settings = cloud.stage_env(env, "feedback")
        self.assertEqual(settings["ENABLE_AUTONOMOUS_PUBLISHING"], "false")
        self.assertEqual(settings["STUDIO_INSTAGRAM_INSIGHTS_TOKEN"], "insights")
        self.assertNotIn("INSTAGRAM_ACCESS_TOKEN", settings)
        self.assertNotIn("YOUTUBE_REFRESH_TOKEN", settings)
        self.assertNotIn("STUDIO_ANALYTICS_REFRESH_TOKEN", cloud.stage_env(env, "prepare"))

    def test_separate_publish_context_requires_manifest(self):
        self.env["GITHUB_EVENT_NAME"] = "schedule"
        with self.assertRaises(ValueError):
            cloud.stage_env(self.env, "publish")
        settings = cloud.stage_env(dict(self.env, STUDIO_MANIFEST="d"*64), "publish")
        self.assertEqual(settings["INSTAGRAM_ACCESS_TOKEN"], "private-upload")
        self.assertNotIn("PEXELS_API_KEY", settings)
        self.assertEqual(settings["ENABLE_SHORTS_REELS"], "true")
        self.assertEqual(settings["ENABLE_YOUTUBE_LONG_VIDEO"], "false")

    def test_pod_has_no_credentials_or_host_paths_and_no_implicit_capacity(self):
        spec = cloud.pod_spec(self.env)["spec"]
        self.assertFalse(spec["automountServiceAccountToken"])
        self.assertNotIn("private-upload", json.dumps(spec))
        self.assertTrue(all("persistentVolumeClaim" in v for v in spec["volumes"]))
        self.assertTrue(spec["volumes"][1]["persistentVolumeClaim"]["readOnly"])
        for invalid in (dict(CLOUD_ZERO_COST_CONFIRMED="false"), dict(CLOUD_MODEL_CLAIM="state"),
                        dict(CLOUD_RUNTIME_IMAGE="latest"), dict(CLOUD_STATE_CLAIM="/tmp/cache")):
            with self.assertRaises(ValueError):
                cloud.pod_spec(dict(self.env, **invalid))

    def test_wrong_volume_cannot_start_fresh_journal(self):
        with patch.object(cloud, "kubectl") as kube, patch.object(cloud, "remote") as remote, \
                patch.object(cloud.subprocess, "check_output", return_value=b"source"):
            kube.return_value.stdout = b'{"spec":{"accessModes":["ReadWriteMany"]}}'
            with self.assertRaisesRegex(ValueError, "exclusive"):
                cloud.start(self.env)
            self.assertEqual(kube.call_count, 1)
            kube.return_value.stdout = b'{"spec":{"accessModes":["ReadWriteOncePod"]}}'
            remote.return_value.stdout = b"different-volume"
            with self.assertRaisesRegex(ValueError, "Wrong cloud volume"):
                cloud.start(self.env)
            self.assertEqual(self.output.read_text(), "created=true\n")
            remote.assert_called_once_with("cat", "/state/.studio-volume", capture_output=True)

    def test_transfer_corruption_blocks_delivery(self):
        self.env["GITHUB_EVENT_NAME"] = "schedule"
        manifest = ("manifest="+"d"*64+"\nreel=true\n").encode()
        with patch.object(cloud, "remote", side_effect=[None, None, Mock(stdout=manifest), None, None,
                                                       Mock(stdout=b"mismatch")]), \
                self.assertRaisesRegex(ValueError, "transfer"):
            cloud.stage(self.env, "prepare")
        self.assertFalse(self.output.exists())

    def test_scheduled_first_run_produces_sandbox_only_without_exporting_it(self):
        self.env.update(GITHUB_EVENT_NAME="schedule", STUDIO_LONG="true")
        with patch.object(cloud, "run_worker", side_effect=[None, subprocess.CalledProcessError(3, "trial"), None]) as run:
            cloud.stage(self.env, "prepare")
        settings, stage = run.call_args.args
        self.assertEqual(stage, "prepare")
        self.assertEqual(settings["DRY_RUN"], "true")
        self.assertEqual(settings["ENABLE_SHORTS_REELS"], "false")
        self.assertEqual(settings["ENABLE_YOUTUBE_LONG_VIDEO"], "true")
        self.assertNotIn("INSTAGRAM_ACCESS_TOKEN", settings)
        self.assertFalse(self.output.exists())

    def test_missing_documentary_trial_blocks_credentials_and_delivery(self):
        self.env.update(GITHUB_EVENT_NAME="schedule", STUDIO_LONG="true", STUDIO_MANIFEST="d"*64,
                        STUDIO_POLICY=json.dumps(dict(qualified_for_tamil_and_commercial_use=True)))
        live = cloud.stage_env(self.env, "publish")
        with patch.object(cloud, "run_worker", side_effect=[None, subprocess.CalledProcessError(1, "trial")]) as run, \
                self.assertRaises(subprocess.CalledProcessError):
            cloud.stage(self.env, "publish")
        self.assertEqual([c.args[1] for c in run.call_args_list], ["verify-trial", "verify-trial"])
        self.assertEqual([c.args[0]["ENABLE_YOUTUBE_LONG_VIDEO"] for c in run.call_args_list], ["false", "true"])
        for call in run.call_args_list:
            settings = call.args[0]
            self.assertEqual(settings["DRY_RUN"], "true")
            self.assertNotIn("INSTAGRAM_ACCESS_TOKEN", settings)
            self.assertEqual(settings["STUDIO_RUNTIME_ID"], live["STUDIO_RUNTIME_ID"])
            self.assertFalse(json.loads(settings["STUDIO_POLICY"])["qualified_for_tamil_and_commercial_use"])
        changed = cloud.stage_env(dict(self.env, STUDIO_POLICY='{"writer":["new"]}'), "prepare")
        self.assertNotEqual(live["STUDIO_RUNTIME_ID"], changed["STUDIO_RUNTIME_ID"])

    def test_no_work_does_not_create_release(self):
        with patch.object(cloud, "remote", side_effect=[None, Mock(stdout=b"")]):
            cloud.stage(self.env, "prepare")
        self.assertFalse(self.output.exists())

    def test_corrupt_weight_is_never_visible_as_an_installed_model(self):
        root = self.output.parent
        def failed_download(role, dest):
            path = dest / "model.bin"
            path.write_bytes(b"bad")
            cloud_models.verify(path, SimpleNamespace(size=3, lfs=SimpleNamespace(sha256="0"*64)))
        with patch.object(cloud_models, "snapshot", side_effect=failed_download), \
                self.assertRaisesRegex(ValueError, "integrity"):
            cloud_models.install(root, "whisper-ta")
        self.assertFalse((root / "whisper-ta").exists())

    def test_successful_sandbox_only_returns_a_manifest(self):
        manifest = ("manifest=" + "1"*64 + "\nreel=true\n").encode()
        with patch.object(cloud, "remote", side_effect=[None, Mock(stdout=manifest)]) as execute:
            cloud.stage(self.env, "prepare")
        self.assertEqual(self.output.read_bytes(), manifest)
        self.assertEqual(execute.call_count, 2)
        self.assertFalse((self.output.parent / "vertical.mp4").exists())
