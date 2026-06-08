"""Stage 4: Brevo transactional email sending."""

from __future__ import annotations

import os
import time
from typing import Any, Optional

import requests
from dotenv import load_dotenv

from utils.logger import log_api_call, log_api_response, log_exception, success, warning


load_dotenv()

BREVO_SEND_EMAIL_ENDPOINT = os.getenv(
    "BREVO_SEND_EMAIL_ENDPOINT",
    "https://api.brevo.com/v3/smtp/email",
)
REQUEST_TIMEOUT_SECONDS = 10
MAX_RETRIES = 3


def send_outreach_email(contact: dict[str, str]) -> dict[str, Any]:
    """Send one personalized outreach email through Brevo."""
    api_key = os.getenv("BREVO_API_KEY", "").strip()
    sender_email = os.getenv("SENDER_EMAIL", "").strip()
    sender_name = os.getenv("SENDER_NAME", "Sachin").strip() or "Sachin"

    if _env_bool("DRY_RUN_EMAILS", default=False) or _env_bool("MOCK_MODE", default=False):
        success(f"Dry run: would send email to {contact.get('email', 'unknown email')}.")
        return {
            "contact": contact,
            "sent": False,
            "status": "dry_run",
            "status_code": None,
            "message_id": None,
        }

    if not api_key:
        return _failed(contact, "BREVO_API_KEY is missing.")

    if not sender_email:
        return _failed(contact, "SENDER_EMAIL is missing.")

    recipient_email = contact.get("email", "").strip()
    if not recipient_email:
        return _failed(contact, "Contact is missing an email address.")

    first_name = _first_name(contact.get("name", "there"))
    company_domain = contact.get("company_domain", "your company")
    title = contact.get("title", "a leader")

    subject = f"Quick idea for {company_domain}"
    body = (
        f"Hi {first_name},\n\n"
        f"I came across {company_domain} and noticed your role as {title}.\n\n"
        "I'm reaching out because we help teams discover similar high-fit companies, "
        "identify decision-makers, and automate personalized outreach without manual "
        "handoffs.\n\n"
        "Thought this could be relevant if your team is exploring better outbound or "
        "growth automation. Would you be open to a quick conversation this week?\n\n"
        f"Best,\n{sender_name}"
    )

    headers = {
        "api-key": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    payload = {
        "sender": {"name": sender_name, "email": sender_email},
        "to": [{"email": recipient_email, "name": contact.get("name", "")}],
        "subject": subject,
        "textContent": body,
    }

    response = _post_with_backoff(BREVO_SEND_EMAIL_ENDPOINT, headers, payload)
    if response is None:
        return _failed(contact, "Brevo request failed after retries.")

    if response.status_code not in (200, 201, 202):
        return _failed(contact, f"Brevo returned HTTP {response.status_code}.", response.status_code)

    try:
        body_json = response.json()
    except ValueError:
        body_json = {}

    message_id = body_json.get("messageId") or body_json.get("message_id")
    success(f"Brevo sent email to {recipient_email}.")
    return {
        "contact": contact,
        "sent": True,
        "status": "sent",
        "status_code": response.status_code,
        "message_id": message_id,
    }


def _post_with_backoff(
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
) -> Optional[requests.Response]:
    for attempt in range(MAX_RETRIES):
        try:
            log_api_call("POST", url, headers=headers, payload=payload)
            response = requests.post(
                url,
                headers=headers,
                json=payload,
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
            log_api_response(url, response.status_code, response.text)

            if response.status_code == 429:
                wait_seconds = 2**attempt
                warning(f"Brevo rate limit hit. Retrying in {wait_seconds}s.")
                time.sleep(wait_seconds)
                continue

            return response

        except requests.Timeout as exc:
            log_exception("Brevo request timed out", exc)
        except requests.RequestException as exc:
            log_exception("Brevo network error", exc)

        time.sleep(2**attempt)

    warning("Brevo retry limit reached.")
    return None


def _failed(
    contact: dict[str, str],
    reason: str,
    status_code: Optional[int] = None,
) -> dict[str, Any]:
    warning(f"Brevo send failed for {contact.get('email', 'unknown email')}: {reason}")
    return {
        "contact": contact,
        "sent": False,
        "status": "failed",
        "status_code": status_code,
        "error": reason,
    }


def _first_name(name: str) -> str:
    clean_name = (name or "").strip()
    if not clean_name:
        return "there"
    return clean_name.split()[0]


def _env_bool(name: str, default: bool = False) -> bool:
    raw_value = os.getenv(name)
    if raw_value is None:
        return default
    return raw_value.strip().lower() in {"1", "true", "yes", "y", "on"}
