"""Notify a Gmail inbox from itself; never include raw platform errors or tokens."""
import os
import smtplib
import ssl
from email.message import EmailMessage


def notify(env):
    address = env.get("ALERT_GMAIL_ADDRESS", "").strip()
    password = env.get("ALERT_GMAIL_APP_PASSWORD", "").replace(" ", "")
    if not address or not password:
        raise SystemExit("Missing ALERT_GMAIL_ADDRESS or ALERT_GMAIL_APP_PASSWORD repository secret")
    repo, run, attempt = env["GITHUB_REPOSITORY"], env["GITHUB_RUN_ID"], env["GITHUB_RUN_ATTEMPT"]
    message = EmailMessage()
    message["From"] = message["To"] = address
    message["Subject"] = f"[Tamil video] Delivery failed: run {run}, attempt {attempt}"
    message.set_content(
        f"The production publishing run did not finish successfully.\n"
        f"Stage: {env.get('FAILED_STAGE') or 'See workflow log'}\n"
        f"{env['GITHUB_SERVER_URL']}/{repo}/actions/runs/{run}/attempts/{attempt}\n\n"
        "Some destinations may already be live. Check delivery receipts before retrying; "
        "do not manually repost a video with a confirmed platform ID."
    )
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20, context=ssl.create_default_context()) as client:
            client.login(address, password)
            client.send_message(message)
    except (smtplib.SMTPException, OSError) as exc:
        raise SystemExit(f"Email alert not confirmed ({type(exc).__name__}); inspect Gmail settings") from None


if __name__ == "__main__":
    notify(os.environ)
