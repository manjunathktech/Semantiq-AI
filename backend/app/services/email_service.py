import html
import logging
from email.message import EmailMessage
from email.utils import formataddr
import smtplib

import httpx

from ..config import settings

log = logging.getLogger("Sematiq AI")

METHOD_GOOGLE = "Google"
METHOD_PASSWORD = "Email and password"


def _device_label(user_agent: str | None) -> str:
    ua = (user_agent or "").lower()

    if "edg/" in ua:
        browser = "Microsoft Edge"
    elif "chrome/" in ua:
        browser = "Google Chrome"
    elif "firefox/" in ua:
        browser = "Mozilla Firefox"
    elif "safari/" in ua:
        browser = "Safari"
    else:
        browser = "Unknown browser"

    if "windows" in ua:
        os_name = "Windows"
    elif "mac os" in ua:
        os_name = "macOS"
    elif "android" in ua:
        os_name = "Android"
    elif "iphone" in ua or "ipad" in ua:
        os_name = "iOS"
    elif "linux" in ua:
        os_name = "Linux"
    else:
        os_name = "Unknown device"

    return f"{browser} on {os_name}"


def _build_email(user, login_method: str, request=None):
    email = user.email
    name = user.name or "there"

    user_agent = request.headers.get("user-agent", "") if request else ""
    device = _device_label(user_agent)

    safe_name = html.escape(name)
    safe_email = html.escape(email)
    safe_method = html.escape(login_method)
    safe_device = html.escape(device)

    subject = "New sign-in to your SEMANTIQ AI account"

    text = f"""Hi {name},

We noticed a new sign-in to your SEMANTIQ AI account.

Account: {email}
Sign-in method: {login_method}
Device: {device}

If this was you, no action is needed.

If you don't recognize this activity, please secure your account immediately.

Regards,
SEMANTIQ AI Security Team
"""

    html_body = f"""
<!DOCTYPE html>
<html>
<body style="font-family: Arial, sans-serif; background:#f5f7fb; padding:30px;">
    <div style="max-width:600px; margin:auto; background:white; padding:30px;
                border-radius:12px;">
        <h2 style="margin-top:0;">SEMANTIQ AI</h2>

        <h3>New sign-in to your account</h3>

        <p>Hi {safe_name},</p>

        <p>We noticed a new sign-in to your SEMANTIQ AI account.</p>

        <div style="background:#f5f7fb; padding:16px; border-radius:8px;">
            <p><strong>Account:</strong> {safe_email}</p>
            <p><strong>Sign-in method:</strong> {safe_method}</p>
            <p><strong>Device:</strong> {safe_device}</p>
        </div>

        <p>If this was you, no action is needed.</p>

        <p>
            If you don't recognize this activity, please secure your account
            immediately.
        </p>

        <p>Regards,<br>SEMANTIQ AI Security Team</p>
    </div>
</body>
</html>
"""

    return subject, text, html_body


def _send_console(user, login_method: str, request=None):
    subject, text, html_body = _build_email(user, login_method, request)

    print("\n" + "=" * 60)
    print("SEMANTIQ AI LOGIN NOTIFICATION")
    print("=" * 60)
    print(f"To: {user.email}")
    print(f"Subject: {subject}")
    print()
    print(text)
    print("=" * 60 + "\n")


def _send_resend(user, login_method: str, request=None):
    subject, text, html_body = _build_email(user, login_method, request)

    if not settings.EMAIL_API_KEY:
        raise RuntimeError("EMAIL_API_KEY is not configured")

    if not settings.EMAIL_FROM:
        raise RuntimeError("EMAIL_FROM is not configured")

    response = httpx.post(
        "https://api.resend.com/emails",
        headers={
            "Authorization": f"Bearer {settings.EMAIL_API_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "from": settings.EMAIL_FROM,
            "to": [user.email],
            "subject": subject,
            "text": text,
            "html": html_body,
        },
        timeout=15,
    )

    if response.status_code >= 400:
        raise RuntimeError(
            f"Resend HTTP {response.status_code}: {response.text[:300]}"
        )


def _send_smtp(user, login_method: str, request=None):
    subject, text, html_body = _build_email(user, login_method, request)

    if not settings.SMTP_HOST:
        raise RuntimeError("SMTP_HOST is not configured")

    if not settings.SMTP_USERNAME:
        raise RuntimeError("SMTP_USERNAME is not configured")

    if not settings.EMAIL_API_KEY:
        raise RuntimeError(
            "EMAIL_API_KEY is missing. For SMTP, use your Gmail App Password."
        )

    if not settings.EMAIL_FROM:
        raise RuntimeError("EMAIL_FROM is not configured")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.EMAIL_FROM
    msg["To"] = user.email

    msg.set_content(text)
    msg.add_alternative(html_body, subtype="html")

    with smtplib.SMTP(
        settings.SMTP_HOST,
        settings.SMTP_PORT,
        timeout=20,
    ) as server:
        server.ehlo()
        server.starttls()
        server.ehlo()
        server.login(
            settings.SMTP_USERNAME,
            settings.EMAIL_API_KEY,
        )
        server.send_message(msg)

    log.info("SMTP login notification accepted for %s", user.email)


def send_login_notification(user, login_method: str, request=None):
    provider = (settings.EMAIL_PROVIDER or "none").lower()

    try:
        if provider == "none":
            return

        if provider == "console":
            _send_console(user, login_method, request)

        elif provider == "resend":
            _send_resend(user, login_method, request)

        elif provider == "smtp":
            _send_smtp(user, login_method, request)

        else:
            raise RuntimeError(f"Unknown EMAIL_PROVIDER: {provider}")

        log.info(
            "Login notification sent (method=%s)",
            login_method,
        )

    except Exception as exc:
        # Email failure must never prevent a successful login.
        log.error(
            "Login notification email failed (provider=%s): %s",
            provider,
            exc,
        )


def queue_login_notification(background_tasks, user, login_method: str, request=None):
    background_tasks.add_task(
        send_login_notification,
        user,
        login_method,
        request,
    )