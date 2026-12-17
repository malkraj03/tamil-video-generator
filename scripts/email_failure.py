"""Send one failure alert over the configured transport; never log credentials."""
import http.client
import json
import os
import smtplib
import ssl
from contextlib import suppress
from email.message import EmailMessage
from datetime import datetime, timezone


def notify(env):
    address = env.get("ALERT_GMAIL_ADDRESS", "").strip()
    password = env.get("ALERT_GMAIL_APP_PASSWORD", "").replace(" ", "")
    api_key = env.get("ALERT_RESEND_API_KEY", "").strip()
    if not address or not (password or api_key):
        raise SystemExit("Configure ALERT_GMAIL_ADDRESS and a Gmail App Password or HTTPS mail key")
    repo, run, attempt = env["GITHUB_REPOSITORY"], env["GITHUB_RUN_ID"], env["GITHUB_RUN_ATTEMPT"]
    message = EmailMessage()
    message["From"] = message["To"] = address
    message["Message-ID"] = f"<alert-{repo.replace('/', '-')}-{run}-{attempt}@users.noreply.github.com>"
    warning = env.get("ALERT_SEVERITY") == "WARNING"
    subject = "Delivery completed with provider incidents" if warning else "Delivery failed"
    message["Subject"] = f"[Tamil video] {subject}: run {run}, attempt {attempt}"
    status = ("The production run completed with a provider circuit opening." if warning else
              "The production publishing run did not finish successfully.")
    if env.get("BUDGET_NOTICE"):
        message.replace_header("Subject", f"[Tamil video] Production delayed: run {run}")
        status = "No generation admitted; the production release is waiting."
    if env.get("DAILY_REPORT"):
        message.replace_header("Subject", f"[Tamil video] Daily production report ({env['RUN_RESULT']}): run {run}")
        status = env["DAILY_REPORT"]
    message.set_content(
        f"{status}\n"
        f"Severity: {env.get('ALERT_SEVERITY') or 'ERROR'}\n"
        f"Workflow: {repo} / {run} / attempt {attempt}\n"
        f"Reported at: {datetime.now(timezone.utc).isoformat()}\n"
        f"Stage: {env.get('FAILED_STAGE') or 'See workflow log'}\n"
        f"{env.get('DELIVERY_DIAGNOSTIC') or 'No stage checkpoint available; see the linked log.'}\n"
        f"{env['GITHUB_SERVER_URL']}/{repo}/actions/runs/{run}/attempts/{attempt}\n\n"
        "Some destinations may already be live. Check delivery receipts before retrying; "
        "do not manually repost a video with a confirmed platform ID."
    )
    if api_key:
        sender = env.get("ALERT_RESEND_FROM", "").strip()
        if not sender:
            raise SystemExit("Set ALERT_RESEND_FROM to an authorized Resend sender")
        connection = http.client.HTTPSConnection("api.resend.com", timeout=20)
        try:
            connection.request("POST", "/emails", json.dumps({
                "from": sender, "to": [address], "subject": str(message["Subject"]),
                "text": message.get_content(),
            }), {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json",
                 "User-Agent": "daily-delivery-alert/1", "Idempotency-Key": f"alert-{repo.replace('/', '-')}-{run}-{attempt}"})
            status = connection.getresponse().status
            if not 200 <= status < 300:
                raise SystemExit(f"HTTPS email rejected (HTTP {status}); check API key and sender authorization")
        except (OSError, http.client.HTTPException) as exc:
            raise SystemExit(f"HTTPS email acceptance not confirmed ({type(exc).__name__}); not resending") from None
        finally:
            connection.close()
        return
    tls = ssl.create_default_context()
    for port in (465, 587):
        client = None
        stage = "connect"
        try:
            if port == 465:
                client = smtplib.SMTP_SSL("smtp.gmail.com", port, timeout=15, context=tls)
            else:
                client = smtplib.SMTP("smtp.gmail.com", port, timeout=15)
                stage = "STARTTLS"
                client.starttls(context=tls)
            stage = "authenticate"
            client.login(address, password)
            stage = "submit"
            client.send_message(message)
            return
        except smtplib.SMTPAuthenticationError as exc:
            raise SystemExit(f"Gmail rejected authentication (SMTP {exc.smtp_code}); check the inbox and App Password") from None
        except (OSError, smtplib.SMTPException) as exc:
            reason = f"SMTP {port} {stage}: {type(exc).__name__}"
            if stage == "submit":
                raise SystemExit(f"{reason}; acceptance not confirmed, not resending") from None
            if port == 587 or isinstance(exc, ssl.SSLCertVerificationError):
                raise SystemExit(f"{reason}; secure notification transport unavailable") from None
            print(f"{reason}; trying verified STARTTLS on port 587")
        finally:
            if client is not None:
                with suppress(smtplib.SMTPException, OSError):
                    client.close()


if __name__ == "__main__":
    try:
        notify(os.environ)
    except SystemExit as exc:
        # notify raises only fixed diagnostics, never the SMTP response or credentials.
        if os.getenv("GITHUB_ACTIONS") == "true":
            print(f"::warning title=Email alert not confirmed::{exc}")
        raise
