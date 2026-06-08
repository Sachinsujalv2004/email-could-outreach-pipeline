"""Normalization and deduplication helpers."""

from __future__ import annotations

import re
from typing import Any, Optional
from urllib.parse import urlparse


DOMAIN_RE = re.compile(
    r"^(?=.{1,253}$)(?!-)([a-zA-Z0-9-]{1,63}\.)+[a-zA-Z]{2,63}$"
)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def clean_domain(value: Optional[str]) -> str:
    """Normalize a domain or URL into a clean bare domain."""
    if not value:
        return ""

    text = str(value).strip().lower()
    if not text:
        return ""

    if "@" in text and "://" not in text:
        text = text.split("@", 1)[1]

    if "://" not in text:
        text = f"https://{text}"

    parsed = urlparse(text)
    domain = parsed.netloc or parsed.path
    domain = domain.split("@")[-1].split(":")[0].strip(".")

    if domain.startswith("www."):
        domain = domain[4:]

    return domain if is_valid_domain(domain) else ""


def is_valid_domain(domain: Optional[str]) -> bool:
    """Return True when the input looks like a real domain name."""
    if not domain:
        return False
    return bool(DOMAIN_RE.match(domain))


def dedupe_domains(domains: list[str]) -> list[str]:
    """Remove duplicate and invalid domains while preserving order."""
    seen: set[str] = set()
    clean_domains: list[str] = []

    for domain in domains:
        clean = clean_domain(domain)
        if clean and clean not in seen:
            seen.add(clean)
            clean_domains.append(clean)

    return clean_domains


def normalize_linkedin_url(url: Optional[str]) -> str:
    """Normalize LinkedIn profile URLs for duplicate detection."""
    if not url:
        return ""

    text = str(url).strip()
    if not text:
        return ""

    if "://" not in text:
        text = f"https://{text}"

    parsed = urlparse(text)
    host = parsed.netloc.lower()
    path = parsed.path.rstrip("/").lower()

    if host.startswith("www."):
        host = host[4:]

    if "linkedin.com" not in host:
        return ""

    return f"{host}{path}"


def dedupe_people(people: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove duplicate people by LinkedIn URL."""
    seen: set[str] = set()
    unique_people: list[dict[str, Any]] = []

    for person in people:
        linkedin_key = normalize_linkedin_url(person.get("linkedin_url"))
        if linkedin_key and linkedin_key not in seen:
            seen.add(linkedin_key)
            unique_people.append(person)

    return unique_people


def dedupe_emails(contacts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove duplicate contacts by email address."""
    seen: set[str] = set()
    unique_contacts: list[dict[str, Any]] = []

    for contact in contacts:
        email = str(contact.get("email", "")).strip().lower()
        if EMAIL_RE.match(email) and email not in seen:
            seen.add(email)
            contact["email"] = email
            unique_contacts.append(contact)

    return unique_contacts
