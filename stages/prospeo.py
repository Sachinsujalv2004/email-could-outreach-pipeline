"""Stage 2: Prospeo decision-maker discovery."""

from __future__ import annotations

import os
import time
from typing import Any, Optional

import requests
from dotenv import load_dotenv

from utils.dedupe import clean_domain, dedupe_people
from utils.logger import log_api_call, log_api_response, log_exception, success, warning
from utils.storage import save_json


load_dotenv()

# Replace this with the exact Prospeo people search endpoint from your plan/docs.
PROSPEO_PEOPLE_SEARCH_ENDPOINT = os.getenv(
    "PROSPEO_PEOPLE_SEARCH_ENDPOINT",
    "https://api.prospeo.io/search-person",
)
REQUEST_TIMEOUT_SECONDS = 10
MAX_RETRIES = 3

DECISION_MAKER_KEYWORDS = (
    "ceo",
    "chief executive officer",
    "founder",
    "co founder",
    "cto",
    "chief technology officer",
    "chief technical officer",
    "coo",
    "chief operating officer",
    "cmo",
    "chief marketing officer",
    "vp sales",
    "vp of sales",
    "vice president sales",
    "vice president of sales",
    "vp marketing",
    "vp of marketing",
    "vice president marketing",
    "vice president of marketing",
    "head of growth",
    "head growth",
    "head of sales",
    "head sales",
)
DECISION_MAKER_TITLES = [
    "CEO",
    "Founder",
    "Co-Founder",
    "CTO",
    "COO",
    "CMO",
    "VP Sales",
    "VP Marketing",
    "Head of Growth",
    "Head of Sales",
]


def find_decision_makers(company_domains: list[str]) -> list[dict[str, str]]:
    """Find decision-makers for company domains and keep LinkedIn-backed contacts."""
    api_key = os.getenv("PROSPEO_API_KEY", "").strip()
    max_contacts_per_company = _get_int_env("MAX_CONTACTS_PER_COMPANY", default=2)
    max_pages_per_company = _get_int_env("PROSPEO_MAX_PAGES_PER_COMPANY", default=3)
    clean_domains = [domain for domain in (clean_domain(item) for item in company_domains) if domain]

    if not clean_domains:
        warning("Prospeo skipped because there are no company domains to search.")
        save_json("prospeo_results.json", [])
        return []

    if _env_bool("MOCK_MODE", default=False):
        mock_people = _mock_decision_makers(clean_domains, max_contacts_per_company)
        save_json("prospeo_results.json", mock_people)
        success(f"Mock Prospeo returned {len(mock_people)} decision-makers with LinkedIn URLs.")
        return mock_people

    if not api_key:
        warning("PROSPEO_API_KEY is missing. Prospeo cannot be called yet.")
        save_json("prospeo_results.json", [])
        return []

    headers = {
        "X-KEY": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    people: list[dict[str, str]] = []

    for domain in clean_domains:
        company_people: list[dict[str, str]] = []
        page = 1

        while len(company_people) < max_contacts_per_company and page <= max_pages_per_company:
            payload = {
                "page": page,
                "filters": {
                    "company": {
                        "websites": {
                            "include": [domain],
                        }
                    },
                    "person_job_title": {
                        "include": DECISION_MAKER_TITLES,
                        "match_mode": "CONTAINS",
                    },
                    "person_seniority": {
                        "include": ["C-Suite", "Founder/Owner", "Vice President", "Head"],
                    },
                },
            }

            response = _post_with_backoff(PROSPEO_PEOPLE_SEARCH_ENDPOINT, headers, payload)
            if response is None:
                break

            if response.status_code >= 400:
                warning(f"Prospeo returned HTTP {response.status_code} for {domain}. Skipping.")
                break

            try:
                body = response.json()
            except ValueError as exc:
                log_exception(f"Prospeo returned invalid JSON for {domain}", exc)
                break

            company_people.extend(_extract_people(body, domain))
            company_people = dedupe_people(company_people)

            if not _has_next_page(body, page):
                break

            page += 1

        people.extend(company_people[:max_contacts_per_company])

    unique_people = dedupe_people(people)
    save_json("prospeo_results.json", unique_people)

    if unique_people:
        success(f"Prospeo found {len(unique_people)} decision-makers with LinkedIn URLs.")
    else:
        warning("Prospeo returned no decision-makers with LinkedIn URLs.")

    return unique_people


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
                warning(f"Prospeo rate limit hit. Retrying in {wait_seconds}s.")
                time.sleep(wait_seconds)
                continue

            return response

        except requests.Timeout as exc:
            log_exception("Prospeo request timed out", exc)
        except requests.RequestException as exc:
            log_exception("Prospeo network error", exc)

        time.sleep(2**attempt)

    warning("Prospeo retry limit reached. Continuing with partial results.")
    return None


def _extract_people(body: Any, company_domain: str) -> list[dict[str, str]]:
    """Extract decision-makers from common Prospeo response shapes."""
    records = _records_from_body(body)
    people: list[dict[str, str]] = []

    for record in records:
        if not isinstance(record, dict):
            continue

        person = record.get("person") if isinstance(record.get("person"), dict) else record
        company = record.get("company") if isinstance(record.get("company"), dict) else {}

        name = _extract_name(person)
        title = str(
            person.get("current_job_title")
            or person.get("title")
            or person.get("job_title")
            or person.get("position")
            or ""
        ).strip()
        linkedin_url = _extract_linkedin_url(person)
        domain = clean_domain(
            record.get("company_domain")
            or record.get("domain")
            or person.get("company_domain")
            or person.get("domain")
            or company.get("domain")
            or company.get("website")
            or company.get("website_url")
            or company_domain
        )

        if not name or not title or not linkedin_url:
            continue

        if not _is_decision_maker(title):
            continue

        people.append(
            {
                "company_domain": domain or company_domain,
                "name": name,
                "title": title,
                "linkedin_url": linkedin_url,
                "person_id": str(person.get("person_id") or record.get("person_id") or "").strip(),
            }
        )

    return dedupe_people(people)


def _records_from_body(body: Any) -> list[Any]:
    if isinstance(body, list):
        return body

    if not isinstance(body, dict):
        return []

    records = body.get("people") or body.get("results") or body.get("contacts") or body.get("data") or []

    if isinstance(records, dict):
        return records.get("people") or records.get("items") or records.get("results") or []

    return records if isinstance(records, list) else []


def _has_next_page(body: Any, current_page: int) -> bool:
    if not isinstance(body, dict):
        return False

    pagination = body.get("pagination")
    if not isinstance(pagination, dict):
        return False

    total_page = pagination.get("total_page") or pagination.get("total_pages")
    if isinstance(total_page, int):
        return current_page < total_page

    return False


def _extract_name(record: dict[str, Any]) -> str:
    name = str(record.get("name") or record.get("full_name") or "").strip()
    if name:
        return name

    first_name = str(record.get("first_name") or "").strip()
    last_name = str(record.get("last_name") or "").strip()
    return f"{first_name} {last_name}".strip()


def _extract_linkedin_url(record: dict[str, Any]) -> str:
    linkedin_url = (
        record.get("linkedin_url")
        or record.get("linkedin")
        or record.get("profile_url")
        or record.get("linkedin_profile_url")
    )

    social_urls = record.get("social_urls") or record.get("social") or {}
    if not linkedin_url and isinstance(social_urls, dict):
        linkedin_url = social_urls.get("linkedin") or social_urls.get("linkedin_url")

    return str(linkedin_url or "").strip()


def _is_decision_maker(title: str) -> bool:
    normalized = (
        title.lower()
        .replace("&", " and ")
        .replace("/", " ")
        .replace("-", " ")
        .replace(",", " ")
    )
    normalized = " ".join(normalized.split())
    padded = f" {normalized} "

    return any(f" {keyword} " in padded for keyword in DECISION_MAKER_KEYWORDS)


def _get_int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _env_bool(name: str, default: bool = False) -> bool:
    raw_value = os.getenv(name)
    if raw_value is None:
        return default
    return raw_value.strip().lower() in {"1", "true", "yes", "y", "on"}


def _mock_decision_makers(
    company_domains: list[str],
    max_contacts_per_company: int,
) -> list[dict[str, str]]:
    names = [
        ("Maya Chen", "VP Sales"),
        ("Arjun Mehta", "Head of Growth"),
        ("Lena Ortiz", "CMO"),
        ("Noah Kim", "CTO"),
        ("Priya Shah", "Founder"),
    ]
    people: list[dict[str, str]] = []

    for domain_index, domain in enumerate(company_domains):
        for contact_index in range(max_contacts_per_company):
            name, title = names[(domain_index + contact_index) % len(names)]
            linkedin_slug = name.lower().replace(" ", "-")
            people.append(
                {
                    "company_domain": domain,
                    "name": name,
                    "title": title,
                    "linkedin_url": f"https://www.linkedin.com/in/{linkedin_slug}-{domain_index}",
                    "person_id": f"mock-person-{domain_index}-{contact_index}",
                }
            )

    return dedupe_people(people)
