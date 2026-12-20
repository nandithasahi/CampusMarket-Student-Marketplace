from abc import ABC, abstractmethod
from dataclasses import dataclass
from email.message import EmailMessage
import logging
import smtplib

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SentEmail:
    to: str
    subject: str
    body: str


class EmailProvider(ABC):
    """Interface for sending transactional emails (Mailpit locally, Brevo in prod)."""

    @abstractmethod
    def send_email(self, to: str, subject: str, body: str) -> None:
        """Send an email to the recipient."""


class SMTPEmailProvider(EmailProvider):
    """SMTP email provider for local Mailpit testing."""

    def __init__(self, host: str, port: int, sender: str, timeout: float = 5.0) -> None:
        self.host = host
        self.port = port
        self.sender = sender
        self.timeout = timeout

    def send_email(self, to: str, subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["From"] = self.sender
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)

        with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as client:
            client.send_message(msg)
        logger.info("Sent email via SMTP to %s", to)


class BrevoEmailProvider(EmailProvider):
    """Brevo transactional email HTTP API provider (free tier: 300 emails/day)."""

    def __init__(self, api_key: str, sender: str, timeout: float = 8.0) -> None:
        self.api_key = api_key
        self.sender = sender
        self.timeout = timeout

    def send_email(self, to: str, subject: str, body: str) -> None:
        headers = {
            "api-key": self.api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        payload = {
            "sender": {"email": self.sender, "name": "CampusMarket"},
            "to": [{"email": to}],
            "subject": subject,
            "textContent": body,
        }
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(
                "https://api.brevo.com/v3/smtp/email",
                headers=headers,
                json=payload,
            )
            resp.raise_for_status()
        logger.info("Sent email via Brevo to %s", to)


class InMemoryEmailProvider(EmailProvider):
    """In-memory email provider used in automated tests."""

    def __init__(self) -> None:
        self.outbox: list[SentEmail] = []

    def send_email(self, to: str, subject: str, body: str) -> None:
        self.outbox.append(SentEmail(to=to, subject=subject, body=body))

    def clear(self) -> None:
        self.outbox.clear()


def get_email_provider() -> EmailProvider:
    """Factory returning the configured EmailProvider."""
    settings = get_settings()
    if settings.email_provider == "memory":
        return InMemoryEmailProvider()
    if settings.email_provider == "brevo" and settings.brevo_api_key:
        return BrevoEmailProvider(
            api_key=settings.brevo_api_key,
            sender=settings.email_from,
        )
    return SMTPEmailProvider(
        host=settings.smtp_host,
        port=settings.smtp_port,
        sender=settings.email_from,
    )
