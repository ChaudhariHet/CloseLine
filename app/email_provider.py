"""Generic EmailProvider interface, Brevo HTTP API implementation, and safety helpers."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import hashlib
import hmac
import html
import logging
import os
import re
import uuid

import httpx

from .security import env_int

logger = logging.getLogger("uvicorn.error")

VALID_MODES = ("simulated", "test", "live")
BREVO_SMTP_URL = "https://api.brevo.com/v3/smtp/email"


class EmailConfigError(RuntimeError):
    """Raised when EMAIL_MODE or required email settings are invalid/missing."""


class EmailDeliveryError(RuntimeError):
    """Raised when an email provider rejects or fails a send request."""


def get_email_mode() -> str:
    raw = os.getenv("EMAIL_MODE", "").strip().lower()
    if not raw:
        return "simulated"
    if raw not in VALID_MODES:
        raise EmailConfigError("Invalid EMAIL_MODE: must be simulated, test, or live.")
    return raw


def get_brevo_api_key() -> str:
    return (os.getenv("BREVO_API_KEY") or os.getenv("Brevo_API_KEY") or "").strip()


def get_sender_email() -> str:
    return os.getenv("EMAIL_SENDER_EMAIL", "").strip()


def get_sender_name() -> str:
    return os.getenv("EMAIL_SENDER_NAME", "").strip()


def get_physical_address() -> str:
    return os.getenv("EMAIL_PHYSICAL_ADDRESS", "").strip()


def get_test_allowlist() -> set[str]:
    raw = os.getenv("EMAIL_TEST_ALLOWLIST", "")
    parts = re.split(r"[,;\s]+", raw.strip()) if raw.strip() else []
    return {p.lower() for p in parts if p}


def get_webhook_secret() -> str:
    return os.getenv("EMAIL_WEBHOOK_SECRET", "").strip()


def get_daily_send_limit() -> int:
    return env_int("DAILY_EMAIL_SEND_LIMIT", 50)


def get_public_base_url(fallback: str = "") -> str:
    raw = os.getenv("PUBLIC_BASE_URL", "").strip()
    candidate = raw or fallback.strip()
    if not candidate:
        return ""
    if not candidate.lower().startswith(("http://", "https://")):
        raise EmailConfigError("PUBLIC_BASE_URL must start with http:// or https://.")
    return candidate.rstrip("/")


def email_mode_status() -> dict:
    """Return non-sensitive mode readiness status for UI and preflight checks."""
    try:
        mode = get_email_mode()
    except EmailConfigError:
        return {
            "mode": "simulated",
            "mode_label": "Invalid",
            "provider": "none",
            "ready": False,
            "missing": ["valid EMAIL_MODE (simulated, test, or live)"],
            "webhook_enabled": bool(get_webhook_secret()),
        }

    if mode == "simulated":
        return {
            "mode": "simulated",
            "mode_label": "Simulated",
            "provider": "simulated",
            "ready": True,
            "missing": [],
            "webhook_enabled": bool(get_webhook_secret()),
        }

    missing: list[str] = []
    if not get_brevo_api_key():
        missing.append("BREVO_API_KEY")
    if not get_sender_email():
        missing.append("EMAIL_SENDER_EMAIL")

    if mode == "test":
        if not get_test_allowlist():
            missing.append("EMAIL_TEST_ALLOWLIST")
    elif mode == "live":
        if not get_sender_name():
            missing.append("EMAIL_SENDER_NAME")
        if not get_physical_address():
            missing.append("EMAIL_PHYSICAL_ADDRESS")
        if not get_webhook_secret():
            missing.append("EMAIL_WEBHOOK_SECRET")

    return {
        "mode": mode,
        "mode_label": mode.capitalize(),
        "provider": "brevo",
        "ready": len(missing) == 0,
        "missing": missing,
        "webhook_enabled": bool(get_webhook_secret()),
    }


@dataclass
class EmailMessage:
    to_email: str
    to_name: str
    subject: str
    text_body: str
    html_body: str
    sender_email: str
    sender_name: str
    unsubscribe_url: str
    reply_to_email: str | None = None
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class SendResult:
    provider: str
    mode: str
    message_id: str | None
    simulated: bool


class EmailProvider(ABC):
    @abstractmethod
    def send(self, msg: EmailMessage) -> SendResult:
        """Send an approved email message and return provider metadata."""


class SimulatedEmailProvider(EmailProvider):
    def send(self, msg: EmailMessage) -> SendResult:
        return SendResult(
            provider="simulated",
            mode="simulated",
            message_id=f"sim-{uuid.uuid4().hex[:12]}",
            simulated=True,
        )


class BrevoEmailProvider(EmailProvider):
    def __init__(self, api_key: str, mode: str):
        self.api_key = api_key
        self.mode = mode

    def send(self, msg: EmailMessage) -> SendResult:
        payload = {
            "sender": {"name": msg.sender_name, "email": msg.sender_email},
            "to": [{"email": msg.to_email, "name": msg.to_name}],
            "subject": msg.subject,
            "textContent": msg.text_body,
            "htmlContent": msg.html_body,
            "headers": {
                "List-Unsubscribe": f"<{msg.unsubscribe_url}>",
                "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
                **msg.headers,
            },
        }
        if msg.reply_to_email:
            payload["replyTo"] = {"email": msg.reply_to_email}
        headers = {
            "api-key": self.api_key,
            "accept": "application/json",
            "content-type": "application/json",
        }
        try:
            resp = httpx.post(BREVO_SMTP_URL, headers=headers, json=payload, timeout=20.0)
            resp.raise_for_status()
            data = resp.json() if resp.content else {}
            raw_id = data.get("messageId") if isinstance(data, dict) else None
            return SendResult(
                provider="brevo",
                mode=self.mode,
                message_id=str(raw_id) if raw_id else None,
                simulated=False,
            )
        except httpx.HTTPStatusError as exc:
            logger.warning("Brevo send failed (status=%s)", exc.response.status_code)
            raise EmailDeliveryError(f"Email provider rejected the request (HTTP {exc.response.status_code}).")
        except Exception as exc:
            logger.warning("Brevo send failed (%s)", type(exc).__name__)
            raise EmailDeliveryError("Email provider request failed.")


def get_provider(mode: str) -> EmailProvider:
    if mode == "simulated":
        return SimulatedEmailProvider()
    return BrevoEmailProvider(api_key=get_brevo_api_key(), mode=mode)


def format_email_bodies(
    raw_body: str,
    sender_name: str,
    physical_address: str,
    unsubscribe_url: str,
) -> tuple[str, str]:
    """Append sender name, physical address, and unsubscribe link to text and HTML bodies."""
    text_body = (
        f"{raw_body.rstrip()}\n\n"
        f"---\n"
        f"{sender_name}\n"
        f"{physical_address}\n"
        f"Unsubscribe: {unsubscribe_url}\n"
    )
    escaped_body = html.escape(raw_body.rstrip()).replace("\n", "<br>\n")
    escaped_sender = html.escape(sender_name)
    escaped_addr = html.escape(physical_address)
    escaped_url = html.escape(unsubscribe_url, quote=True)
    html_body = (
        f"<div>{escaped_body}</div>"
        f"<hr>"
        f'<p style="font-size:12px;color:#666;">'
        f"{escaped_sender}<br>{escaped_addr}<br>"
        f'<a href="{escaped_url}">Unsubscribe</a>'
        f"</p>"
    )
    return text_body, html_body


def verify_webhook_signature(raw_body: bytes, signature_header: str | None) -> bool:
    """Verify HMAC-SHA256 webhook signature against EMAIL_WEBHOOK_SECRET."""
    secret = get_webhook_secret()
    if not secret or not signature_header:
        return False
    candidate = signature_header.strip()
    if candidate.lower().startswith("sha256="):
        candidate = candidate[7:].strip()
    if not candidate:
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(candidate.lower(), expected.lower())
