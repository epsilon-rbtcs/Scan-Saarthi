"""
SMTP delivery for authentication email.
"""

import smtplib
import ssl
from email.message import EmailMessage

import config


def is_smtp_configured() -> bool:
    credentials_valid = bool(config.SMTP_USERNAME) == bool(config.SMTP_PASSWORD)
    return (
        bool(config.SMTP_HOST and config.SMTP_FROM_EMAIL)
        and 0 < config.SMTP_PORT < 65536
        and credentials_valid
    )


def send_login_otp_email(recipient: str, otp: str, expires_in_seconds: int) -> None:
    if not is_smtp_configured():
        raise RuntimeError("SMTP settings are incomplete.")

    message = EmailMessage()
    message["Subject"] = "Your ScanSaarthi login verification code"
    message["From"] = config.SMTP_FROM_EMAIL
    message["To"] = recipient
    message.set_content(
        "Use this code to complete your ScanSaarthi login:\n\n"
        f"{otp}\n\n"
        f"This code expires in {max(1, expires_in_seconds // 60)} minutes. "
        "If you did not request it, you can ignore this email."
    )

    with smtplib.SMTP(
        config.SMTP_HOST,
        config.SMTP_PORT,
        timeout=config.SMTP_TIMEOUT_SECONDS,
    ) as server:
        server.ehlo()
        if config.SMTP_USE_TLS:
            server.starttls(context=ssl.create_default_context())
            server.ehlo()
        if config.SMTP_USERNAME:
            server.login(config.SMTP_USERNAME, config.SMTP_PASSWORD)
        server.send_message(message)
