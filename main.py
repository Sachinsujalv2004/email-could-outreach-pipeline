"""CLI orchestration for the automated cold outreach pipeline."""

from __future__ import annotations

import sys
from typing import Any, Callable

from dotenv import load_dotenv
from rich import box
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.table import Table

from stages.brevo import send_outreach_email
from stages.eazyreach import resolve_emails
from stages.ocean import get_similar_companies
from stages.prospeo import find_decision_makers
from utils.dedupe import clean_domain
from utils.logger import banner, console, error, section, setup_debug_logging, success, warning
from utils.storage import save_json


def main() -> int:
    """Run the full pipeline from seed domain to optional email sending."""
    load_dotenv()
    setup_debug_logging()

    if len(sys.argv) != 2:
        error("Usage: python main.py stripe.com")
        return 1

    seed_domain = clean_domain(sys.argv[1])
    if not seed_domain:
        error("Invalid seed domain. Example: python main.py stripe.com")
        return 1

    banner(seed_domain)

    companies = _run_stage(
        "[1/4] Ocean.io: Finding similar companies...",
        get_similar_companies,
        seed_domain,
    )
    people = _run_stage(
        "[2/4] Prospeo: Finding decision-makers...",
        find_decision_makers,
        companies,
    )
    contacts = _run_stage(
        "[3/4] Prospeo: Enriching verified emails...",
        resolve_emails,
        people,
    )

    section("Pipeline Summary")
    _print_summary(seed_domain, companies, people, contacts)

    if not contacts:
        warning("No verified or mock-verified emails are available. Nothing to send.")
        save_json(
            "final_results.json",
            {
                "seed_domain": seed_domain,
                "companies": companies,
                "people": people,
                "contacts": contacts,
                "send_results": [],
                "status": "no_contacts",
            },
        )
        return 0

    answer = console.input("\n[bold yellow]Send emails now? yes/no:[/] ").strip().lower()
    if answer != "yes":
        warning("Send skipped by user confirmation checkpoint.")
        save_json(
            "final_results.json",
            {
                "seed_domain": seed_domain,
                "companies": companies,
                "people": people,
                "contacts": contacts,
                "send_results": [],
                "status": "send_skipped",
            },
        )
        return 0

    section("[4/4] Brevo: Sending Outreach")
    send_results = _send_emails(contacts)
    sent_count = sum(1 for result in send_results if result.get("sent"))
    dry_run_count = sum(1 for result in send_results if result.get("status") == "dry_run")
    failed_count = len(send_results) - sent_count - dry_run_count

    save_json(
        "final_results.json",
        {
            "seed_domain": seed_domain,
            "companies": companies,
            "people": people,
            "contacts": contacts,
            "send_results": send_results,
            "status": "completed",
        },
    )

    success(
        f"Pipeline complete. Sent: {sent_count}. "
        f"Dry run: {dry_run_count}. Failed: {failed_count}."
    )
    return 0


def _run_stage(
    description: str,
    stage_function: Callable[..., Any],
    *args: Any,
) -> Any:
    with Progress(
        SpinnerColumn(style="cyan"),
        TextColumn("[bold cyan]{task.description}"),
        TimeElapsedColumn(),
        console=console,
        transient=True,
    ) as progress:
        task_id = progress.add_task(description, total=None)
        result = stage_function(*args)
        progress.update(task_id, completed=1)
        return result


def _print_summary(
    seed_domain: str,
    companies: list[str],
    people: list[dict[str, str]],
    contacts: list[dict[str, str]],
) -> None:
    summary = (
        f"[dim]Seed domain:[/] [bold white]{seed_domain}[/]\n"
        f"[dim]Companies found:[/] [bold green]{len(companies)}[/]\n"
        f"[dim]Decision-makers found:[/] [bold green]{len(people)}[/]\n"
        f"[dim]Verified/mock emails:[/] [bold green]{len(contacts)}[/]"
    )
    console.print(Panel(summary, border_style="cyan", box=box.SIMPLE, padding=(1, 2)))

    if companies:
        company_table = Table(
            title="Similar Companies",
            box=box.SIMPLE,
            header_style="bold cyan",
        )
        company_table.add_column("Domain", style="cyan")
        for company in companies:
            company_table.add_row(company)
        console.print(company_table)

    table = Table(
        title="Ready Contacts",
        box=box.SIMPLE_HEAVY,
        header_style="bold cyan",
        show_lines=False,
    )
    table.add_column("Name", style="white", no_wrap=True)
    table.add_column("Title", style="magenta")
    table.add_column("Company", style="cyan")
    table.add_column("Email", style="green")
    table.add_column("Status", style="yellow")

    if contacts:
        for contact in contacts:
            table.add_row(
                contact.get("name", ""),
                contact.get("title", ""),
                contact.get("company_domain", ""),
                contact.get("email", ""),
                contact.get("email_status", ""),
            )
    else:
        table.add_row("-", "-", "-", "-", "-")

    console.print(table)


def _send_emails(contacts: list[dict[str, str]]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    with Progress(
        SpinnerColumn(style="cyan"),
        TextColumn("[bold cyan]{task.description}"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task_id = progress.add_task("Sending personalized emails...", total=len(contacts))
        for contact in contacts:
            results.append(send_outreach_email(contact))
            progress.advance(task_id)
    return results


if __name__ == "__main__":
    raise SystemExit(main())
