"""Alert delivery (Discord Webhook, Telegram Bot) + CSV audit log + Markdown digest."""

from __future__ import annotations

import csv
import html
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from .config import EDUCATIONAL_DISCLAIMER, Settings
from .models import AlertRecord

AUDIT_CSV_HEADERS = [
    "logged_at_utc",
    "filed_at",
    "form_type",
    "accession_number",
    "company_name",
    "ticker_or_cik",
    "event_type",
    "materiality_score",
    "sentiment",
    "alert_triggered",
    "discord_sent",
    "telegram_sent",
    "model_used",
    "plain_english_summary",
    "why_traders_care",
    "filing_url",
    "disclaimer",
]

_SENTIMENT_COLOR = {
    "bullish": 0x16A34A,  # green
    "bearish": 0xDC2626,  # red
    "neutral": 0x64748B,  # slate
}

_SENTIMENT_BADGE = {
    "bullish": "BULLISH",
    "bearish": "BEARISH",
    "neutral": "NEUTRAL",
}


def send_discord_alert(webhook_url: str, record: AlertRecord) -> bool:
    """Send a rich Discord embed for a high-materiality SEC catalyst."""
    if not webhook_url:
        return False

    a = record.analysis
    color = _SENTIMENT_COLOR.get(a.sentiment, 0x64748B)
    badge = _SENTIMENT_BADGE.get(a.sentiment, a.sentiment.upper())

    payload = {
        "username": "SEC Catalyst Bot",
        "embeds": [
            {
                "title": f"[{a.materiality_score}/10 | {badge}] {a.company_name} ({a.ticker_or_cik}) — {record.form_type}",
                "url": record.filing_url,
                "color": color,
                "description": a.plain_english_summary,
                "fields": [
                    {"name": "Event Type", "value": a.event_type, "inline": True},
                    {"name": "Materiality", "value": f"{a.materiality_score} / 10", "inline": True},
                    {"name": "Sentiment", "value": badge, "inline": True},
                    {"name": "Why Traders Care", "value": a.why_traders_care, "inline": False},
                    {
                        "name": "Official SEC Filing",
                        "value": f"[View on SEC EDGAR]({record.filing_url})",
                        "inline": False,
                    },
                ],
                "footer": {"text": a.disclaimer or EDUCATIONAL_DISCLAIMER},
                "timestamp": record.logged_at_utc,
            }
        ],
    }

    try:
        resp = requests.post(webhook_url, json=payload, timeout=15)
        return 200 <= resp.status_code < 300
    except requests.RequestException:
        return False


def send_discord_teaser(
    webhook_url: str,
    record: AlertRecord,
    whop_checkout_url: str = "",
) -> bool:
    """Send a public free-tier teaser embed that drives upgrades to the paid VIP channels."""
    if not webhook_url:
        return False

    a = record.analysis
    color = _SENTIMENT_COLOR.get(a.sentiment, 0x64748B)
    badge = _SENTIMENT_BADGE.get(a.sentiment, a.sentiment.upper())
    upgrade_line = (
        f"[Unlock Real-Time VIP Alerts + Full AI Breakdown]({whop_checkout_url})"
        if whop_checkout_url
        else "Upgrade to VIP for instant real-time 8-K, Form 4 insider buys, and 13D activist feeds."
    )

    payload = {
        "username": "SEC Catalyst Preview",
        "embeds": [
            {
                "title": f"[FREE PREVIEW | {a.materiality_score}/10 {badge}] {a.company_name} ({a.ticker_or_cik}) — {record.form_type}",
                "url": record.filing_url,
                "color": color,
                "description": (
                    f"**Event:** {a.event_type}\n"
                    f"High-materiality filing detected by SEC Catalyst Bot.\n\n"
                    f"**VIP Members received the full plain-English summary & trader breakdown first.**\n"
                    f"{upgrade_line}"
                ),
                "fields": [
                    {"name": "Materiality", "value": f"{a.materiality_score} / 10", "inline": True},
                    {"name": "Sentiment", "value": badge, "inline": True},
                    {"name": "Official Filing", "value": f"[EDGAR Link]({record.filing_url})", "inline": True},
                ],
                "footer": {"text": a.disclaimer or EDUCATIONAL_DISCLAIMER},
                "timestamp": record.logged_at_utc,
            }
        ],
    }

    try:
        resp = requests.post(webhook_url, json=payload, timeout=15)
        return 200 <= resp.status_code < 300
    except requests.RequestException:
        return False


def route_discord_alert(settings: Settings, record: AlertRecord) -> bool:
    """Route VIP real-time alerts by SEC form type and optionally post a free teaser card."""
    form_upper = record.form_type.upper()
    vip_webhook = settings.discord_webhook_url
    if form_upper in {"4", "4/A"} and settings.discord_vip_form4_webhook_url:
        vip_webhook = settings.discord_vip_form4_webhook_url
    elif ("13D" in form_upper or "13G" in form_upper) and settings.discord_vip_13d_webhook_url:
        vip_webhook = settings.discord_vip_13d_webhook_url

    vip_sent = send_discord_alert(vip_webhook, record) if vip_webhook else False

    teaser_sent = False
    if (
        settings.discord_free_webhook_url
        and record.analysis.materiality_score >= settings.free_teaser_min_score
    ):
        teaser_sent = send_discord_teaser(
            settings.discord_free_webhook_url,
            record,
            whop_checkout_url=settings.whop_checkout_url,
        )

    return vip_sent or teaser_sent


def send_telegram_alert(bot_token: str, chat_id: str, record: AlertRecord) -> bool:
    """Send an HTML-formatted Telegram alert via Bot API."""
    if not bot_token or not chat_id:
        return False

    a = record.analysis
    badge = _SENTIMENT_BADGE.get(a.sentiment, a.sentiment.upper())
    text = (
        f"<b>[{a.materiality_score}/10 | {badge}] {html.escape(a.company_name)} "
        f"({html.escape(a.ticker_or_cik)})</b>\n"
        f"<b>Form:</b> {html.escape(record.form_type)} | <b>Event:</b> {html.escape(a.event_type)}\n\n"
        f"{html.escape(a.plain_english_summary)}\n\n"
        f"<b>Why Traders Care:</b> {html.escape(a.why_traders_care)}\n\n"
        f"<a href=\"{html.escape(record.filing_url)}\">Read official SEC EDGAR filing</a>\n"
        f"<i>{html.escape(a.disclaimer or EDUCATIONAL_DISCLAIMER)}</i>"
    )

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    try:
        resp = requests.post(
            url,
            json={
                "chat_id": chat_id,
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=15,
        )
        return 200 <= resp.status_code < 300
    except requests.RequestException:
        return False


def append_audit_log(csv_path: Path, records: list[AlertRecord]) -> None:
    """Append timestamped records to output/alert_audit_log.csv."""
    if not records:
        return

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    file_exists = csv_path.is_file() and csv_path.stat().st_size > 0

    with csv_path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=AUDIT_CSV_HEADERS)
        if not file_exists:
            writer.writeheader()
        for r in records:
            a = r.analysis
            writer.writerow(
                {
                    "logged_at_utc": r.logged_at_utc,
                    "filed_at": r.filed_at,
                    "form_type": r.form_type,
                    "accession_number": r.accession_number,
                    "company_name": a.company_name,
                    "ticker_or_cik": a.ticker_or_cik,
                    "event_type": a.event_type,
                    "materiality_score": a.materiality_score,
                    "sentiment": a.sentiment,
                    "alert_triggered": str(r.alert_triggered),
                    "discord_sent": str(r.discord_sent),
                    "telegram_sent": str(r.telegram_sent),
                    "model_used": r.model_used,
                    "plain_english_summary": a.plain_english_summary,
                    "why_traders_care": a.why_traders_care,
                    "filing_url": r.filing_url,
                    "disclaimer": a.disclaimer or EDUCATIONAL_DISCLAIMER,
                }
            )


def _read_30_day_audit_stats(csv_path: Path) -> tuple[int, int, list[dict[str, str]]]:
    """Read last 30 days of audit rows for transparent performance tracking."""
    if not csv_path.is_file():
        return 0, 0, []

    cutoff = datetime.now(timezone.utc) - timedelta(days=30)
    recent_rows: list[dict[str, str]] = []
    high_count = 0

    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            ts_raw = row.get("logged_at_utc", "")
            try:
                ts = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
            except ValueError:
                ts = datetime.now(timezone.utc)
            if ts >= cutoff:
                recent_rows.append(row)
                if str(row.get("alert_triggered", "")).lower() == "true":
                    high_count += 1

    return len(recent_rows), high_count, recent_rows


def write_latest_alerts_digest(
    settings: Settings,
    run_records: list[AlertRecord],
    min_alert_score: int,
) -> Path:
    """Render output/latest_alerts.md with latest run results and 30-day audit stats."""
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    total_30d, alerts_30d, recent_rows = _read_30_day_audit_stats(settings.audit_csv_file)

    lines: list[str] = [
        "# SEC EDGAR Catalyst Digest",
        "",
        f"- **Last Updated:** {now_utc}",
        f"- **Forms Monitored:** `{', '.join(settings.sec_form_types)}`",
        f"- **Alert Threshold:** `>= {min_alert_score}/10`",
        f"- **30-Day Audit Trail:** `{total_30d}` filings analyzed | `{alerts_30d}` high-materiality alerts logged (`output/alert_audit_log.csv`)",
        f"- **Delivery Channels:** Discord `{'Configured' if settings.has_discord else 'Not configured'}` | Telegram `{'Configured' if settings.has_telegram else 'Not configured'}`",
        "",
        f"> **Disclaimer:** {EDUCATIONAL_DISCLAIMER}",
        "",
    ]

    if run_records:
        sorted_records = sorted(
            run_records,
            key=lambda r: (r.analysis.materiality_score, r.filed_at),
            reverse=True,
        )
        lines.append(f"## Latest Scan ({len(sorted_records)} Filings Scored)")
        lines.append("")
        lines.append("| Score | Sentiment | Ticker / CIK | Company | Form | Event | Filing |")
        lines.append("| :---: | :---: | :--- | :--- | :---: | :--- | :---: |")
        for r in sorted_records:
            a = r.analysis
            flag = "ALERT" if r.alert_triggered else "Log"
            lines.append(
                f"| **{a.materiality_score}/10** ({flag}) | `{a.sentiment.upper()}` | "
                f"`{a.ticker_or_cik}` | {a.company_name} | `{r.form_type}` | {a.event_type} | "
                f"[EDGAR]({r.filing_url}) |"
            )
        lines.append("")
        lines.append("## Catalyst Breakdown")
        lines.append("")
        for r in sorted_records:
            a = r.analysis
            status_tag = "ALERT TRIGGERED" if r.alert_triggered else "Below Alert Threshold"
            lines.extend(
                [
                    f"### {a.company_name} (`{a.ticker_or_cik}`) — {a.materiality_score}/10 `{a.sentiment.upper()}`",
                    f"- **Form:** `{r.form_type}` | **Event:** `{a.event_type}` | **Status:** {status_tag} | **Model:** `{r.model_used}`",
                    f"- **Filed:** `{r.filed_at}` | **Accession:** `{r.accession_number}`",
                    f"- **Summary:** {a.plain_english_summary}",
                    f"- **Why Traders Care:** {a.why_traders_care}",
                    f"- **Source:** [Official SEC EDGAR Filing]({r.filing_url})",
                    "",
                ]
            )
    elif recent_rows:
        lines.append("## Latest Scan")
        lines.append("")
        lines.append("No new unseen filings during this scan. Showing the most recent logged catalysts below:")
        lines.append("")
        lines.append("| Score | Sentiment | Ticker / CIK | Company | Form | Event | Filing |")
        lines.append("| :---: | :---: | :--- | :--- | :---: | :--- | :---: |")
        for row in reversed(recent_rows[-10:]):
            lines.append(
                f"| **{row.get('materiality_score')}/10** | `{str(row.get('sentiment', '')).upper()}` | "
                f"`{row.get('ticker_or_cik')}` | {row.get('company_name')} | `{row.get('form_type')}` | "
                f"{row.get('event_type')} | [EDGAR]({row.get('filing_url')}) |"
            )
        lines.append("")
    else:
        lines.append("## Latest Scan")
        lines.append("")
        lines.append("No filings logged yet. Run `scan` to pull live SEC EDGAR filings.")
        lines.append("")

    settings.latest_md_file.parent.mkdir(parents=True, exist_ok=True)
    settings.latest_md_file.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return settings.latest_md_file
