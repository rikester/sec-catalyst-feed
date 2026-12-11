"""CLI entrypoint for SEC EDGAR Catalyst Bot (scan & watch modes)."""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timezone

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from .config import Settings, load_settings
from .edgar import EdgarClient
from .models import AlertRecord
from .notifier import (
    append_audit_log,
    route_discord_alert,
    send_telegram_alert,
    write_latest_alerts_digest,
)
from .paper_trader import AlpacaPaperTrader, render_paper_status
from .scorer import CatalystScorer
from .site_builder import build_track_record_site
from .state import DeduplicationState

console = Console()


def run_scan_once(
    settings: Settings,
    *,
    limit: int,
    forms: tuple[str, ...],
    min_score: int,
    force: bool = False,
    no_notify: bool = False,
) -> list[AlertRecord]:
    """Execute one live SEC EDGAR scan, score new filings, log audit trail, and notify."""
    edgar = EdgarClient(user_agent=settings.sec_user_agent)
    scorer = CatalystScorer(settings=settings)
    state = DeduplicationState(settings.state_file)
    paper_trader = (
        AlpacaPaperTrader(settings=settings)
        if settings.alpaca_paper_enabled
        else None
    )

    mode_label = (
        f"Gemini ({' -> '.join(settings.gemini_models)})"
        if settings.has_gemini_key
        else "Offline Heuristic (no GEMINI_API_KEY configured)"
    )
    console.print(
        Panel.fit(
            f"[bold cyan]SEC EDGAR Catalyst Bot[/bold cyan]\n"
            f"Forms: [bold]{', '.join(forms)}[/bold] | Limit: [bold]{limit}[/bold] | "
            f"Alert Score >= [bold]{min_score}[/bold]\n"
            f"Scorer: [bold]{mode_label}[/bold] | Seen History: [bold]{state.total_seen}[/bold]",
            border_style="cyan",
        )
    )

    try:
        filings = edgar.fetch_recent_filings(form_types=forms, limit_per_form=max(limit * 2, limit))
    except Exception as exc:
        console.print(f"[bold red]SEC EDGAR fetch failed:[/bold red] {exc}")
        return []

    candidates = []
    skipped_seen = 0
    for filing in filings:
        if not force and state.is_seen(filing.accession_number):
            skipped_seen += 1
            continue
        candidates.append(filing)
        if len(candidates) >= limit:
            break

    if not candidates:
        console.print(
            f"[yellow]No new filings to score.[/yellow] "
            f"(Fetched {len(filings)}, skipped {skipped_seen} already processed.)"
        )
        write_latest_alerts_digest(settings, [], min_alert_score=min_score)
        return []

    console.print(
        f"Fetched [bold]{len(filings)}[/bold] feed entries "
        f"(skipped {skipped_seen} seen). Analyzing [bold]{len(candidates)}[/bold] filing(s)..."
    )

    records: list[AlertRecord] = []
    for idx, filing in enumerate(candidates, start=1):
        console.print(
            f"  [{idx}/{len(candidates)}] Reading [bold]{filing.form_type}[/bold] — "
            f"{filing.company_name} ({filing.accession_number})..."
        )
        enriched = edgar.enrich_with_document_snippet(filing)
        analysis, model_used = scorer.score(enriched)

        triggered = analysis.materiality_score >= min_score
        discord_sent = False
        telegram_sent = False

        record = AlertRecord(
            logged_at_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            filed_at=enriched.filed_at,
            form_type=enriched.form_type,
            accession_number=enriched.accession_number,
            filing_url=enriched.filing_url,
            primary_doc_url=enriched.primary_doc_url,
            analysis=analysis,
            model_used=model_used,
            alert_triggered=triggered,
        )

        if triggered and not no_notify:
            if settings.has_discord:
                discord_sent = route_discord_alert(settings, record)
            if settings.has_telegram:
                telegram_sent = send_telegram_alert(
                    settings.telegram_bot_token,
                    settings.telegram_chat_id,
                    record,
                )
            record = record.model_copy(
                update={"discord_sent": discord_sent, "telegram_sent": telegram_sent}
            )

        if paper_trader is not None and analysis.materiality_score >= settings.paper_min_score:
            pt_res = paper_trader.evaluate_and_trade(record)
            if pt_res.status == "submitted":
                console.print(
                    f"      [bold green]PAPER TRADE:[/bold green] {pt_res.side.upper()} "
                    f"{pt_res.qty} {pt_res.symbol} @ ~${pt_res.est_price:.2f} "
                    f"(TP ${pt_res.take_profit:.2f} / SL ${pt_res.stop_loss:.2f})"
                )
            elif pt_res.status in {"dry_run", "error"}:
                console.print(f"      [yellow]PAPER ({pt_res.status}):[/yellow] {pt_res.reason}")

        state.mark_seen(
            enriched.accession_number,
            form_type=enriched.form_type,
            company_name=analysis.company_name,
            materiality_score=analysis.materiality_score,
            sentiment=analysis.sentiment,
            alert_triggered=triggered,
        )
        records.append(record)

    state.save()
    append_audit_log(settings.audit_csv_file, records)
    digest_path = write_latest_alerts_digest(settings, records, min_alert_score=min_score)
    site_path = build_track_record_site(settings)

    _render_results_table(records)
    alerts_count = sum(1 for r in records if r.alert_triggered)
    console.print(
        f"[bold green]Done.[/bold green] Scored [bold]{len(records)}[/bold] filings "
        f"([bold]{alerts_count}[/bold] >= {min_score}/10).\n"
        f"  Audit CSV : {settings.audit_csv_file}\n"
        f"  Digest MD : {digest_path}\n"
        f"  Live Site : {site_path}\n"
        f"  State JSON: {settings.state_file}"
    )
    return records


def _render_results_table(records: list[AlertRecord]) -> None:
    table = Table(title="SEC Catalyst Scan Results", show_lines=True)
    table.add_column("Score", justify="center", style="bold")
    table.add_column("Sentiment", justify="center")
    table.add_column("Ticker / CIK", style="cyan")
    table.add_column("Company")
    table.add_column("Event", style="magenta")
    table.add_column("Model", style="dim")
    table.add_column("Summary")

    for r in sorted(records, key=lambda x: x.analysis.materiality_score, reverse=True):
        a = r.analysis
        sent_style = {
            "bullish": "green",
            "bearish": "red",
            "neutral": "yellow",
        }.get(a.sentiment, "white")
        score_text = f"[bold green]{a.materiality_score}/10*[/bold green]" if r.alert_triggered else f"{a.materiality_score}/10"
        table.add_row(
            score_text,
            f"[{sent_style}]{a.sentiment.upper()}[/{sent_style}]",
            a.ticker_or_cik,
            a.company_name,
            a.event_type,
            r.model_used,
            a.plain_english_summary,
        )

    console.print(table)


def _parse_forms(raw: str | None, fallback: tuple[str, ...]) -> tuple[str, ...]:
    if not raw:
        return fallback
    parsed = tuple(f.strip().upper() for f in raw.split(",") if f.strip())
    return parsed or fallback


def build_parser(settings: Settings) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sec-catalyst-bot",
        description="Real-time SEC EDGAR 8-K/10-Q/4/13D catalyst monitor with Gemini AI scoring.",
    )
    subparsers = parser.add_subparsers(dest="command")

    def _add_common_flags(sub: argparse.ArgumentParser) -> None:
        sub.add_argument(
            "--limit",
            type=int,
            default=settings.default_scan_limit,
            help=f"Maximum unseen filings to score per scan (default: {settings.default_scan_limit}).",
        )
        sub.add_argument(
            "--forms",
            type=str,
            default=None,
            help=f"Comma-separated SEC forms to monitor (default: {','.join(settings.sec_form_types)}).",
        )
        sub.add_argument(
            "--min-score",
            type=int,
            default=settings.min_alert_score,
            help=f"Minimum materiality score 1-10 to trigger alerts (default: {settings.min_alert_score}).",
        )
        sub.add_argument(
            "--no-notify",
            action="store_true",
            help="Skip Discord/Telegram delivery even if webhooks are configured.",
        )

    scan_parser = subparsers.add_parser(
        "scan",
        help="Run a single live SEC EDGAR scan (default mode; ideal for /schedule).",
    )
    _add_common_flags(scan_parser)
    scan_parser.add_argument(
        "--force",
        action="store_true",
        help="Re-score filings even if their accession numbers are already in work/state.json.",
    )

    watch_parser = subparsers.add_parser(
        "watch",
        help="Continuously poll SEC EDGAR on an interval.",
    )
    _add_common_flags(watch_parser)
    watch_parser.add_argument(
        "--interval",
        type=int,
        default=120,
        help="Polling interval in seconds (default: 120, minimum: 30).",
    )

    subparsers.add_parser(
        "paper-status",
        help="Show live Alpaca PAPER account equity, open positions, and recent orders.",
    )

    subparsers.add_parser(
        "build-site",
        help="Regenerate site/index.html live track-record & Whop landing page from audit CSV.",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    raw_args = list(sys.argv[1:] if argv is None else argv)

    # Default to `scan` if no subcommand is specified (or only flags like `--limit 5`)
    if not raw_args or raw_args[0].startswith("-"):
        if not any(flag in raw_args for flag in ("-h", "--help")):
            raw_args = ["scan", *raw_args]

    parser = build_parser(settings)
    args = parser.parse_args(raw_args)

    forms = _parse_forms(getattr(args, "forms", None), settings.sec_form_types)
    min_score = max(1, min(10, getattr(args, "min_score", settings.min_alert_score)))
    limit = max(1, min(100, getattr(args, "limit", settings.default_scan_limit)))

    if args.command == "paper-status":
        return render_paper_status(settings, console)

    if args.command == "build-site":
        out_path = build_track_record_site(settings)
        console.print(f"[bold green]Generated live track-record site:[/bold green] {out_path}")
        return 0

    if args.command == "watch":
        interval = max(30, args.interval)
        console.print(
            f"[bold cyan]Starting continuous SEC EDGAR watch mode[/bold cyan] "
            f"(every {interval}s; press Ctrl+C to stop)."
        )
        try:
            while True:
                run_scan_once(
                    settings,
                    limit=limit,
                    forms=forms,
                    min_score=min_score,
                    force=False,
                    no_notify=args.no_notify,
                )
                console.print(f"[dim]Sleeping {interval}s until next poll...[/dim]")
                time.sleep(interval)
        except KeyboardInterrupt:
            console.print("\n[yellow]Watch stopped by user.[/yellow]")
            return 0

    run_scan_once(
        settings,
        limit=limit,
        forms=forms,
        min_score=min_score,
        force=getattr(args, "force", False),
        no_notify=getattr(args, "no_notify", False),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
