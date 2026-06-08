"""Stage 1: Ocean.io lookalike company discovery."""

from __future__ import annotations

import os
import time
from typing import Any, Optional

import requests
from dotenv import load_dotenv

from utils.dedupe import clean_domain, dedupe_domains
from utils.logger import error, log_api_call, log_api_response, log_exception, success, warning
from utils.storage import save_json


load_dotenv()

# Replace this with the exact Ocean.io endpoint from your account documentation if needed.
OCEAN_LOOKALIKE_ENDPOINT = os.getenv(
    "OCEAN_LOOKALIKE_ENDPOINT",
    "https://api.ocean.io/v3/search/companies",
)
REQUEST_TIMEOUT_SECONDS = 10
MAX_RETRIES = 3


def get_similar_companies(seed_domain: str) -> list[str]:
    """Call Ocean.io and return clean lookalike company domains."""
    api_key = os.getenv("OCEAN_API_KEY", "").strip()
    max_companies = _get_int_env("MAX_COMPANIES", default=5)
    seed_domain = clean_domain(seed_domain)

    if not seed_domain:
        error("Ocean.io skipped because the seed domain is invalid.")
        save_json("ocean_results.json", [])
        return []

    if _env_bool("MOCK_MODE", default=False):
        mock_domains = _mock_similar_domains(seed_domain, max_companies)
        save_json("ocean_results.json", mock_domains)
        success(f"Mock Ocean.io returned {len(mock_domains)} similar companies.")
        return mock_domains

    if not api_key:
        warning("OCEAN_API_KEY is missing. Ocean.io cannot be called yet.")
        save_json("ocean_results.json", [])
        return []

    headers = {
        "X-Api-Token": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    domains: list[str] = []
    per_page = min(max(max_companies, 1), 50)
    search_after = ""

    while len(domains) < max_companies:
        payload = {
            "size": per_page,
            "fields": ["domain", "rootUrl", "name"],
            "companiesFilters": {
                "lookalikeDomains": [seed_domain],
                "excludeDomains": [seed_domain],
            },
        }
        if search_after:
            payload["searchAfter"] = search_after

        response = _post_with_backoff(OCEAN_LOOKALIKE_ENDPOINT, headers, payload)
        if response is None:
            break

        if response.status_code >= 400:
            warning(f"Ocean.io returned HTTP {response.status_code}. Using partial results.")
            break

        try:
            body = response.json()
        except ValueError as exc:
            log_exception("Ocean.io returned invalid JSON", exc)
            break

        page_domains = _extract_domains(body)
        domains.extend(page_domains)
        domains = dedupe_domains(domains)

        search_after = _next_search_after(body)
        if len(domains) >= max_companies or not search_after:
            break

    final_domains = dedupe_domains(domains)[:max_companies]
    save_json("ocean_results.json", final_domains)

    if final_domains:
        success(f"Ocean.io found {len(final_domains)} similar companies.")
    else:
        warning("Ocean.io returned no similar companies.")

    return final_domains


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
                warning(f"Ocean.io rate limit hit. Retrying in {wait_seconds}s.")
                time.sleep(wait_seconds)
                continue

            return response

        except requests.Timeout as exc:
            log_exception("Ocean.io request timed out", exc)
        except requests.RequestException as exc:
            log_exception("Ocean.io network error", exc)

        time.sleep(2**attempt)

    warning("Ocean.io retry limit reached. Returning partial results.")
    return None


def _extract_domains(body: Any) -> list[str]:
    """Extract domains from common Ocean.io response shapes."""
    if isinstance(body, list):
        records = body
    elif isinstance(body, dict):
        records = (
            body.get("companies")
            or body.get("lookalikes")
            or body.get("results")
            or body.get("data")
            or []
        )
    else:
        records = []

    if isinstance(records, dict):
        records = records.get("items") or records.get("companies") or records.get("results") or []

    domains: list[str] = []
    for record in records:
        if isinstance(record, str):
            domains.append(record)
            continue

        if not isinstance(record, dict):
            continue

        company = record.get("company") if isinstance(record.get("company"), dict) else {}
        domain = (
            record.get("domain")
            or record.get("company_domain")
            or record.get("primary_domain")
            or record.get("website")
            or record.get("website_url")
            or record.get("url")
            or company.get("domain")
            or company.get("rootUrl")
        )
        domains.append(str(domain or ""))

    return dedupe_domains(domains)


def _next_search_after(body: Any) -> str:
    if not isinstance(body, dict):
        return ""

    return str(body.get("searchAfter") or "").strip()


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


def _mock_similar_domains(seed_domain: str, max_companies: int) -> list[str]:
    fixtures = {
        "stripe.com": [
            "adyen.com",
            "checkout.com",
            "plaid.com",
            "squareup.com",
            "braintreepayments.com",
        ]
    }
    fallback = [
        "example-payments.com",
        "samplegrowth.io",
        "northstarcrm.com",
        "atlasautomation.ai",
        "brightpipeline.co",
    ]
    return dedupe_domains(fixtures.get(seed_domain, fallback))[:max_companies]
