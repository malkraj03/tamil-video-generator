"""GitHub-hosted controller for a disposable private cloud studio pod."""
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path


def required(env, key, pattern):
    value = env.get(key, "")
    if not re.fullmatch(pattern, value):
        raise ValueError("Missing or invalid " + key)
    return value


def pod_name(env):
    run = required(env, "GITHUB_RUN_ID", r"\d+")
    attempt = required(env, "GITHUB_RUN_ATTEMPT", r"\d+")
    return f"studio-{run}-{attempt}"


def pod_spec(env):
    required(env, "CLOUD_ZERO_COST_CONFIRMED", "true")
    required(env, "STUDIO_VOLUME_ID", r"[a-zA-Z0-9_-]{8,100}")
    required(env, "CLOUD_MODEL_SET", r"[a-zA-Z0-9_-]{8,100}")
    required(env, "GITHUB_SHA", "[a-f0-9]{40}")
    if not isinstance(json.loads(env["STUDIO_POLICY"]), dict):
        raise ValueError("Invalid model policy")
    image = r"[a-zA-Z0-9._:/-]+@sha256:[a-f0-9]{64}"
    dns = r"[a-z0-9](?:[-a-z0-9]{0,61}[a-z0-9])?"
    state = required(env, "CLOUD_STATE_CLAIM", dns)
    models = required(env, "CLOUD_MODEL_CLAIM", dns)
    if state == models:
        raise ValueError("Use separate state and model volumes")
    security = {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}}
    mounts = [{"name": "models", "mountPath": "/models", "readOnly": True}]
    worker = {
        "name": "studio", "image": required(env, "CLOUD_RUNTIME_IMAGE", image),
        "command": ["sleep", "infinity"], "workingDir": "/app",
        "volumeMounts": mounts + [{"name": "state", "mountPath": "/state"}],
        "securityContext": security,
    }
    ollama = {
        "name": "ollama", "image": required(env, "CLOUD_OLLAMA_IMAGE", image),
        "command": ["/bin/ollama", "serve"], "volumeMounts": mounts,
        "env": [{"name": k, "value": v} for k, v in {
            "HOME": "/tmp", "OLLAMA_HOST": "127.0.0.1:11434", "OLLAMA_NO_CLOUD": "1",
            "OLLAMA_MODELS": "/models/ollama", "OLLAMA_NOPRUNE": "1",
        }.items()],
        "securityContext": security,
        "readinessProbe": {"exec": {"command": ["/bin/ollama", "list"]}, "periodSeconds": 5},
    }
    return {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": pod_name(env)}, "spec": {
        "automountServiceAccountToken": False, "enableServiceLinks": False,
        "restartPolicy": "Never", "activeDeadlineSeconds": 21000,
        "nodeSelector": {"tamil-studio": "zero-budget"},
        "securityContext": {"runAsNonRoot": True, "runAsUser": 10001, "runAsGroup": 10001,
                            "seccompProfile": {"type": "RuntimeDefault"}},
        "containers": [worker, ollama],
        "volumes": [{"name": "state", "persistentVolumeClaim": {"claimName": state}},
                    {"name": "models", "persistentVolumeClaim": {"claimName": models, "readOnly": True}}],
    }}


def stage_env(env, stage):
    scheduled = env["GITHUB_EVENT_NAME"] == "schedule"
    live = scheduled and env.get("CLOUD_PUBLISH") == "true"
    long_trial = not live and env.get("STUDIO_SANDBOX_SLOT") == "B"
    policy = json.loads(env["STUDIO_POLICY"])
    # Attesting a tested configuration must not invalidate the dry-run evidence.
    tested = dict(policy, qualified_for_tamil_and_commercial_use=False)
    # "local" selects the offline inference adapters *inside* the pod.
    settings = dict(
        STUDIO_MODE="local", STUDIO_DEPLOYMENT="cloud", STUDIO_HOME="/state", STUDIO_MODELS="/models",
        STUDIO_RUNTIME_ID=hashlib.sha256(json.dumps([env["CLOUD_RUNTIME_IMAGE"], env["CLOUD_OLLAMA_IMAGE"],
                                                    env["CLOUD_MODEL_SET"], tested], sort_keys=True).encode()).hexdigest(),
        STUDIO_POLICY=json.dumps(policy if live else tested), STUDIO_SPEECH_PYTHON="/opt/speech/bin/python",
        STUDIO_ASR_PYTHON="/opt/asr/bin/python", STUDIO_AV_REVIEW_PYTHON="/opt/av/bin/python",
        GITHUB_ACTIONS="true", GITHUB_RUN_ID=env["GITHUB_RUN_ID"], GITHUB_SHA=env["GITHUB_SHA"],
        GITHUB_OUTPUT="/tmp/studio-output", GITHUB_STEP_SUMMARY="/tmp/studio-summary",
        COST_MODE="ZERO_BUDGET", FREE_TIER_ONLY="true", TTS_PROVIDER="local",
        DRY_RUN=str(not live).lower(), ENABLE_AUTONOMOUS_PUBLISHING=str(live).lower(),
        STUDIO_MANUAL_TRIAL=str(env["GITHUB_EVENT_NAME"] == "workflow_dispatch").lower(),
        PRODUCTION_PHASE="PHASE_3", CONTENT_MODE="MIXED",
        ENABLE_SHORTS_REELS=str(not long_trial).lower(),
        ENABLE_YOUTUBE_LONG_VIDEO=str(long_trial or (live and env.get("STUDIO_LONG") == "true")).lower(),
        STUDIO_RECOVERY=str(scheduled and env.get("CLOUD_RECOVERY") == "true").lower())
    if stage == "publish":
        if not live:
            raise ValueError("Sandbox cannot publish")
        required(env, "STUDIO_MANIFEST", "[a-f0-9]{64}")
        keys = ("STUDIO_MANIFEST", "YOUTUBE_CHANNEL_ID", "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN",
                "INSTAGRAM_IG_USER_ID", "INSTAGRAM_ACCESS_TOKEN", "IG_ARTIFACT_VIDEO_URL")
    elif stage == "feedback":
        if not live or env.get("STUDIO_INSIGHTS") != "true" or settings["STUDIO_RECOVERY"] == "true":
            raise ValueError("Insights require an opted-in live schedule")
        settings["ENABLE_AUTONOMOUS_PUBLISHING"] = "false"
        keys = ("STUDIO_ANALYTICS_REFRESH_TOKEN", "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET",
                "STUDIO_INSTAGRAM_INSIGHTS_TOKEN")
    elif stage == "prepare":
        keys = ("PIXABAY_API_KEY", "PEXELS_API_KEY", "STUDIO_CREATOR_CHANNELS")
    elif stage == "verify-trial" and not live:
        keys = ()
    else:
        raise ValueError("Unexpected studio stage")
    settings.update({k: env[k] for k in keys if env.get(k)})
    return settings


def kubectl(*args, **kwargs):
    return subprocess.run(["kubectl", *args], check=True, **kwargs)


def remote(*args, **kwargs):
    return kubectl("exec", "-i", pod_name(os.environ), "-c", "studio", "--", *args, **kwargs)


def runtime_archive(revision):
    """Use the same committed renderer assets for rehearsal and cloud startup."""
    return subprocess.check_output([
        "git", "archive", revision, "--", "*.py", "assets/fonts", "assets/beacon.frag",
        "assets/orbit.vert", "assets/orbit.frag", "assets/blue-marble.jpg", "assets/lunar-face.jpg",
        "assets/orbital-sky.jpg", "animation", "config.json",
    ])


def start(env):
    spec = pod_spec(env)
    claim = kubectl("get", "pvc", env["CLOUD_STATE_CLAIM"], "-o", "json", capture_output=True)
    if json.loads(claim.stdout)["spec"]["accessModes"] != ["ReadWriteOncePod"]:
        raise ValueError("Studio journal requires exclusive ReadWriteOncePod storage")
    archive = runtime_archive(env["GITHUB_SHA"])
    kubectl("create", "-f", "-", input=json.dumps(spec).encode())
    with open(env["GITHUB_OUTPUT"], "a") as output:
        print("created=true", file=output)
    kubectl("wait", "--for=condition=Ready", "pod/" + pod_name(env), "--timeout=600s")
    marker = remote("cat", "/state/.studio-volume", capture_output=True).stdout.decode().strip()
    if marker != env["STUDIO_VOLUME_ID"]:
        raise ValueError("Wrong cloud volume; refusing to start a new journal")
    if remote("cat", "/models/.model-set", capture_output=True).stdout.decode().strip() != env["CLOUD_MODEL_SET"]:
        raise ValueError("Wrong cloud model set")
    remote("tar", "-xf", "-", input=archive)
    remote("touch", "/tmp/studio-output")
    if env.get("CLOUD_RECOVERY") != "true":
        remote("env", "STUDIO_MODE=local", "STUDIO_HOME=/tmp/tests", "DRY_RUN=true",
               "GITHUB_ACTIONS=true", "python", "-m", "unittest", "test_studio", "-q")


def run_worker(settings, action):
    # Secrets travel only over the authenticated exec stream, not pod specs, logs or argv.
    remote("python", "-c",
           "import os,json,sys; os.umask(0o077); os.environ.update(json.load(sys.stdin)); "
           "os.execv(sys.executable,[sys.executable,'studio.py',sys.argv[1]])",
           action, input=json.dumps(settings).encode())


def verify_trials(env, *, prepare_missing=False):
    for slot in (("A", "B") if env.get("STUDIO_LONG") == "true" else ("A",)):
        trial = dict(env, CLOUD_PUBLISH="false", STUDIO_SANDBOX_SLOT=slot)
        try:
            run_worker(stage_env(trial, "verify-trial"), "verify-trial")
        except subprocess.CalledProcessError as exc:
            if not prepare_missing or exc.returncode != 3:
                raise
            print(f"Sandbox {slot} required; no live release in this run.", flush=True)
            run_worker(stage_env(trial, "prepare"), "prepare")
            # Never pass a sandbox manifest or Reel to the live workflow outputs.
            return False
    return True


def stage(env, action):
    settings = stage_env(env, action)
    if action in ("publish", "feedback"):
        verify_trials(env)
    elif (action == "prepare" and settings["DRY_RUN"] == "false"
          and settings["STUDIO_RECOVERY"] != "true" and not verify_trials(env, prepare_missing=True)):
        return
    run_worker(settings, action)
    if action != "prepare":
        return
    result = remote("cat", settings["GITHUB_OUTPUT"], capture_output=True).stdout.decode()
    if not result:
        return
    if not re.fullmatch(r"manifest=[a-f0-9]{64}\n(reel=true\n)?", result):
        raise ValueError("Unexpected cloud output")
    if settings["DRY_RUN"] == "false":
        verify_trials(env)
    if "reel=true" in result and settings["DRY_RUN"] == "false":
        path = "/state/live/work/delivery/vertical.mp4"
        local = Path(env["RUNNER_TEMP"]) / "vertical.mp4"
        with local.open("xb") as target:
            remote("cat", path, stdout=target)
        digest = remote("sha256sum", path, capture_output=True).stdout.split()[0].decode()
        with local.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != digest:
                raise ValueError("Incomplete Reel transfer")
    with open(env["GITHUB_OUTPUT"], "a") as output:
        output.write(result)


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "rehearsal-archive":
        sys.stdout.buffer.write(runtime_archive("HEAD"))
    elif action == "start":
        start(os.environ)
    elif action == "stop":
        kubectl("delete", "pod", pod_name(os.environ), "--ignore-not-found", "--wait=false")
    else:
        stage(os.environ, action)
