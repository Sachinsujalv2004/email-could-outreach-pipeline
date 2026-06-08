"""Rich terminal output and debug file logging."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Optional, Union

from rich.console import Console
from rich.panel import Panel


console = Console()
BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data"
DEBUG_LOG_PATH = DATA_DIR / "api_debug.log"


def setup_debug_logging() -> None:
    """Configure file logging for API debugging."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=DEBUG_LOG_PATH,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )


def banner(seed_domain: str) -> None:
    """Print a compact launch banner."""
    console.print(
        Panel.fit(
            f"[bold cyan]Cold Outreach Pipeline[/]\n"
            f"[dim]Seed domain:[/] [bold white]{seed_domain}[/]",
            border_style="cyan",
            padding=(1, 3),
        )
    )


def section(title: str) -> None:
    """Print a section rule."""
    console.rule(f"[bold cyan]{title}[/]", style="cyan")


def progress(message: str) -> None:
    """Print a neutral progress message."""
    console.print(f"[cyan]{message}[/]")


def success(message: str) -> None:
    """Print a success message."""
    console.print(f"[green]{message}[/]")


def warning(message: str) -> None:
    """Print a warning message."""
    console.print(f"[yellow]{message}[/]")


def error(message: str) -> None:
    """Print an error message."""
    console.print(f"[red]{message}[/]")


def log_api_call(
    method: str,
    url: str,
    headers: Optional[dict[str, Any]] = None,
    payload: Optional[dict[str, Any]] = None,
) -> None:
    """Log an API call with sensitive headers redacted."""
    safe_headers = _redact(headers or {})
    safe_payload = _redact(payload or {})
    logging.info(
        "API_CALL method=%s url=%s headers=%s payload=%s",
        method.upper(),
        url,
        json.dumps(safe_headers, default=str),
        json.dumps(safe_payload, default=str),
    )


def log_api_response(url: str, status_code: Union[int, str], body: Any) -> None:
    """Log the response status and a truncated body."""
    if isinstance(body, (dict, list)):
        body_text = json.dumps(body, default=str)
    else:
        body_text = str(body)

    logging.info(
        "API_RESPONSE url=%s status=%s body=%s",
        url,
        status_code,
        body_text[:3000],
    )


def log_exception(context: str, exc: Exception) -> None:
    """Log an exception to the debug file and print a concise terminal error."""
    logging.exception("%s: %s", context, exc)
    error(f"{context}: {exc}")


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: "***REDACTED***" if _is_sensitive_key(key) else _redact(item)
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [_redact(item) for item in value]

    return value


def _is_sensitive_key(key: str) -> bool:
    key_lower = key.lower()
    sensitive_parts = ("key", "token", "authorization", "secret", "password")
    return any(token in key_lower for token in sensitive_parts)


def _redact_headers(headers: dict[str, Any]) -> dict[str, Any]:
    redacted: dict[str, Any] = {}
    for key, value in headers.items():
        if _is_sensitive_key(key):
            redacted[key] = "***REDACTED***"
        else:
            redacted[key] = value
    return redacted
