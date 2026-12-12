"""Notify a Gmail inbox from itself; never include raw platform errors or tokens."""
import os
import smtplib
import ssl
from contextlib import suppress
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
            print(f"::error title=Email alert not confirmed::{exc}")
        raise
