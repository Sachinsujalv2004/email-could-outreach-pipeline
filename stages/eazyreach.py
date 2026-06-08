"""Stage 3: Prospeo email enrichment.

The original assignment listed Eazyreach for email resolution. The updated
assignment guidance says to use Prospeo instead, so this module keeps the same
public function name while calling Prospeo's Enrich Person API.
"""

from __future__ import annotations

import os
import time
from typing import Any, Optional

import requests
from dotenv import load_dotenv

from utils.dedupe import EMAIL_RE, dedupe_emails
from utils.logger import log_api_call, log_api_response, log_exception, success, warning
from utils.storage import save_json


load_dotenv()

PROSPEO_ENRICH_PERSON_ENDPOINT = os.getenv(
    "PROSPEO_ENRICH_PERSON_ENDPOINT",
    "https://api.prospeo.io/enrich-person",
)
REQUEST_TIMEOUT_SECONDS = 10
MAX_RETRIES = 3
VERIFIED_STATUSES = {"verified", "deliverable", "valid"}


def resolve_emails(people: list[dict[str, str]]) -> list[dict[str, str]]:
    """Resolve verified work emails for Prospeo people."""
    if not people:
        warning("Prospeo email enrichment skipped because there are no people to enrich.")
        save_json("eazyreach_results.json", [])
        return []

    if _env_bool("DEMO_MODE", default=False) or _env_bool("MOCK_MODE", default=False):
        contacts = _mock_verified_contacts(people)
        save_json("eazyreach_results.json", contacts)
        success(f"Demo email mode attached mock-verified emails to {len(contacts)} contacts.")
        return contacts

    api_key = os.getenv("PROSPEO_API_KEY", "").strip()
    max_lookups = _get_int_env("MAX_EMAIL_LOOKUPS", default=10)

    if not api_key:
        warning("PROSPEO_API_KEY is missing. Prospeo email enrichment cannot run.")
        save_json("eazyreach_results.json", [])
        return []

    headers = {
        "X-KEY": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    contacts: list[dict[str, str]] = []
    lookups_used = 0

    for person in people:
        if lookups_used >= max_lookups:
            warning(f"MAX_EMAIL_LOOKUPS reached at {max_lookups}. Stopping email enrichment.")
            break

        payload = _build_enrichment_payload(person)
        if not payload["data"]:
            warning(f"Skipping {person.get('name', 'unknown contact')} because enrichment data is missing.")
            continue

        response = _post_with_backoff(PROSPEO_ENRICH_PERSON_ENDPOINT, headers, payload)
        lookups_used += 1

        if response is None:
            continue

        if response.status_code >= 400:
            warning(
                f"Prospeo enrich returned HTTP {response.status_code} "
                f"for {person.get('linkedin_url', person.get('name', 'unknown contact'))}."
            )
            continue

        try:
            body = response.json()
        except ValueError as exc:
            log_exception("Prospeo enrich returned invalid JSON", exc)
            continue

        email, email_status = _extract_email(body)
        if email and email_status in VERIFIED_STATUSES:
            contacts.append(
                {
                    "name": person.get("name", ""),
                    "title": person.get("title", ""),
                    "company_domain": person.get("company_domain", ""),
                    "linkedin_url": person.get("linkedin_url", ""),
                    "email": email.lower(),
                    "email_status": "verified",
                }
            )
        else:
            warning(f"Prospeo did not return a verified email for {person.get('name', 'unknown contact')}.")

    unique_contacts = dedupe_emails(contacts)
    save_json("eazyreach_results.json", unique_contacts)

    if unique_contacts:
        success(f"Prospeo enriched {len(unique_contacts)} verified emails.")
    else:
        warning("Prospeo returned no verified emails.")

    return unique_contacts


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
                warning(f"Prospeo enrich rate limit hit. Retrying in {wait_seconds}s.")
                time.sleep(wait_seconds)
                continue

            return response

        except requests.Timeout as exc:
            log_exception("Prospeo enrich request timed out", exc)
        except requests.RequestException as exc:
            log_exception("Prospeo enrich network error", exc)

        time.sleep(2**attempt)

    warning("Prospeo enrich retry limit reached. Continuing with partial results.")
    return None


def _build_enrichment_payload(person: dict[str, str]) -> dict[str, Any]:
    data: dict[str, str] = {}

    person_id = person.get("person_id", "").strip()
    linkedin_url = person.get("linkedin_url", "").strip()
    name = person.get("name", "").strip()
    company_domain = person.get("company_domain", "").strip()

    if person_id and not person_id.startswith("mock-"):
        data["person_id"] = person_id
    elif linkedin_url:
        data["linkedin_url"] = linkedin_url
        if company_domain:
            data["company_website"] = company_domain
    elif name and company_domain:
        data["full_name"] = name
        data["company_website"] = company_domain

    return {
        "only_verified_email": True,
        "data": data,
    }


def _extract_email(body: Any) -> tuple[str, str]:
    if not isinstance(body, dict):
        return "", ""

    person = body.get("person") if isinstance(body.get("person"), dict) else body
    email_data = person.get("email") if isinstance(person.get("email"), dict) else {}

    email = str(
        email_data.get("email")
        or person.get("email")
        or person.get("work_email")
        or person.get("professional_email")
        or ""
    ).strip()

    status = str(
        email_data.get("status")
        or person.get("email_status")
        or person.get("verification_status")
        or person.get("deliverability")
        or ""
    ).strip().lower()

    return email, status


def _mock_verified_contacts(people: list[dict[str, str]]) -> list[dict[str, str]]:
    test_email = os.getenv("TEST_RECEIVER_EMAIL", "").strip()
    if not EMAIL_RE.match(test_email):
        warning("TEST_RECEIVER_EMAIL is missing or invalid. Demo contacts cannot be created.")
        return []

    contacts = []
    for person in people:
        contacts.append(
            {
                "name": person.get("name", ""),
                "title": person.get("title", ""),
                "company_domain": person.get("company_domain", ""),
                "linkedin_url": person.get("linkedin_url", ""),
                "email": test_email.lower(),
                "email_status": "mock_verified",
            }
        )

    return contacts


def _env_bool(name: str, default: bool = False) -> bool:
    raw_value = os.getenv(name)
    if raw_value is None:
        return default
    return raw_value.strip().lower() in {"1", "true", "yes", "y", "on"}


def _get_int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default
