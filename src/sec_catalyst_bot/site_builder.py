"""Static HTML live track-record & Whop landing page generator (zero hosting cost)."""

from __future__ import annotations

import csv
import html
import json
from datetime import datetime, timezone
from pathlib import Path

from .config import EDUCATIONAL_DISCLAIMER, Settings


def _load_audit_rows(csv_path: Path) -> list[dict[str, str]]:
    if not csv_path.is_file():
        return []
    rows: list[dict[str, str]] = []
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            rows.append(row)
    return rows


def _load_paper_trade_stats(csv_path: Path) -> dict[str, int]:
    if not csv_path.is_file():
        return {"total_logged": 0, "submitted": 0}
    total = 0
    submitted = 0
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            total += 1
            if str(row.get("status", "")).lower() == "submitted":
                submitted += 1
    return {"total_logged": total, "submitted": submitted}


def build_track_record_site(settings: Settings) -> Path:
    """Generate site/index.html directly from alert_audit_log.csv for free GitHub Pages hosting."""
    rows = _load_audit_rows(settings.audit_csv_file)
    paper_stats = _load_paper_trade_stats(settings.paper_trades_csv_file)

    total_analyzed = len(rows)
    triggered_rows = [r for r in rows if str(r.get("alert_triggered", "")).lower() == "true"]
    high_conviction = [
        r for r in triggered_rows if int(r.get("materiality_score") or 0) >= 8
    ]
    bullish_count = sum(
        1 for r in triggered_rows if str(r.get("sentiment", "")).lower() == "bullish"
    )
    bearish_count = sum(
        1 for r in triggered_rows if str(r.get("sentiment", "")).lower() == "bearish"
    )

    recent_alerts = list(reversed(triggered_rows[-80:]))
    alerts_payload = [
        {
            "logged_at": (r.get("logged_at_utc") or "")[:16].replace("T", " "),
            "form": r.get("form_type") or "8-K",
            "ticker": r.get("ticker_or_cik") or "",
            "company": r.get("company_name") or "",
            "event": r.get("event_type") or "",
            "score": int(r.get("materiality_score") or 0),
            "sentiment": (r.get("sentiment") or "neutral").lower(),
            "summary": r.get("plain_english_summary") or "",
            "why": r.get("why_traders_care") or "",
            "url": r.get("filing_url") or "",
        }
        for r in recent_alerts
    ]

    whop_url = settings.whop_checkout_url or "#pricing"
    whop_free_url = settings.whop_free_url or whop_url
    whop_pro_url = settings.whop_pro_url or whop_url
    whop_vip_url = settings.whop_vip_url or whop_url
    updated_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    alerts_json = json.dumps(alerts_payload, ensure_ascii=False).replace("</", "<\\/")

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>SEC Catalyst Feed — Real-Time EDGAR 8-K, Form 4 &amp; 13D Alerts</title>
  <meta name="description" content="Automated SEC EDGAR catalyst monitor scoring 8-K, Form 4 insider buys, and 13D filings in real time with a public timestamped audit log." />
  <style>
    :root {{
      --bg: #070b14;
      --surface: #0f172a;
      --surface-2: #162033;
      --border: #1e293b;
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --accent-strong: #0ea5e9;
      --bull: #22c55e;
      --bear: #ef4444;
      --warn: #f59e0b;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.55;
    }}
    a {{ color: var(--accent); text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    .wrap {{ max-width: 1120px; margin: 0 auto; padding: 0 20px; }}
    header {{
      border-bottom: 1px solid var(--border);
      background: rgba(7, 11, 20, 0.9);
      position: sticky;
      top: 0;
      z-index: 10;
      backdrop-filter: blur(8px);
    }}
    .nav {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 16px 0;
      gap: 16px;
      flex-wrap: wrap;
    }}
    .brand {{ font-weight: 800; font-size: 1.05rem; letter-spacing: 0.3px; color: var(--text); }}
    .brand span {{ color: var(--accent); }}
    .nav-links {{ display: flex; gap: 20px; align-items: center; font-size: 0.92rem; }}
    .btn {{
      display: inline-block;
      background: var(--accent-strong);
      color: #04101d;
      font-weight: 700;
      padding: 10px 18px;
      border-radius: 8px;
      border: 1px solid transparent;
      cursor: pointer;
      transition: transform 0.12s ease, opacity 0.12s ease;
    }}
    .btn:hover {{ opacity: 0.92; text-decoration: none; transform: translateY(-1px); }}
    .btn-outline {{
      background: transparent;
      color: var(--text);
      border-color: var(--border);
    }}
    .hero {{ padding: 64px 0 40px; text-align: center; }}
    .pill {{
      display: inline-block;
      padding: 5px 12px;
      border-radius: 999px;
      background: rgba(56, 189, 248, 0.12);
      color: var(--accent);
      font-size: 0.82rem;
      font-weight: 700;
      letter-spacing: 0.4px;
      margin-bottom: 16px;
    }}
    h1 {{
      margin: 0 auto 16px;
      max-width: 820px;
      font-size: clamp(2rem, 4.5vw, 3.2rem);
      line-height: 1.12;
      letter-spacing: -0.02em;
    }}
    .sub {{
      max-width: 680px;
      margin: 0 auto 28px;
      color: var(--muted);
      font-size: 1.08rem;
    }}
    .hero-cta {{ display: flex; gap: 12px; justify-content: center; flex-wrap: wrap; }}
    .stats {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
      gap: 14px;
      margin: 36px 0;
    }}
    .stat {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 18px 20px;
    }}
    .stat-label {{ font-size: 0.8rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.5px; }}
    .stat-val {{ font-size: 1.85rem; font-weight: 800; margin-top: 4px; }}
    .section {{ padding: 36px 0; }}
    .section-head {{
      display: flex;
      align-items: flex-end;
      justify-content: space-between;
      gap: 16px;
      flex-wrap: wrap;
      margin-bottom: 16px;
    }}
    h2 {{ margin: 0; font-size: 1.55rem; }}
    .controls {{ display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }}
    .chip {{
      background: var(--surface);
      color: var(--muted);
      border: 1px solid var(--border);
      padding: 7px 12px;
      border-radius: 8px;
      font-size: 0.85rem;
      font-weight: 600;
      cursor: pointer;
    }}
    .chip.active {{ background: var(--accent-strong); color: #04101d; border-color: var(--accent-strong); }}
    input[type="search"] {{
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--border);
      padding: 8px 12px;
      border-radius: 8px;
      font-size: 0.88rem;
      min-width: 210px;
    }}
    .table-wrap {{
      overflow-x: auto;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
    }}
    table {{ width: 100%; border-collapse: collapse; min-width: 760px; font-size: 0.9rem; }}
    th, td {{ padding: 12px 14px; text-align: left; border-bottom: 1px solid var(--border); vertical-align: top; }}
    th {{
      font-size: 0.76rem;
      text-transform: uppercase;
      letter-spacing: 0.5px;
      color: var(--muted);
      background: var(--surface-2);
    }}
    .badge {{
      display: inline-block;
      padding: 3px 8px;
      border-radius: 6px;
      font-size: 0.74rem;
      font-weight: 700;
      text-transform: uppercase;
    }}
    .b-bullish {{ background: rgba(34, 197, 94, 0.16); color: #4ade80; }}
    .b-bearish {{ background: rgba(239, 68, 68, 0.16); color: #f87171; }}
    .b-neutral {{ background: rgba(148, 163, 184, 0.16); color: #cbd5e1; }}
    .score {{ font-weight: 800; color: var(--accent); }}
    .summary-cell {{ max-width: 420px; color: #cbd5e1; font-size: 0.85rem; }}
    .pricing-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
      gap: 18px;
      margin-top: 20px;
    }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 26px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
    }}
    .card.featured {{ border-color: var(--accent); box-shadow: 0 0 0 1px rgba(56, 189, 248, 0.25); }}
    .price {{ font-size: 2.2rem; font-weight: 800; margin: 10px 0; }}
    .price span {{ font-size: 0.95rem; color: var(--muted); font-weight: 500; }}
    .card ul {{ padding-left: 18px; color: var(--muted); margin: 14px 0 22px; }}
    .card li {{ margin-bottom: 8px; }}
    .disclaimer {{
      margin: 40px 0 56px;
      padding: 18px 20px;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--muted);
      font-size: 0.84rem;
    }}
  </style>
</head>
<body>
  <header>
    <div class="wrap nav">
      <div class="brand">SEC<span>Catalyst</span>Feed</div>
      <nav class="nav-links">
        <a href="#audit-log">Verified Audit Log</a>
        <a href="#pricing">Pricing</a>
        <a class="btn" href="{html.escape(whop_url)}">Join on Whop</a>
      </nav>
    </div>
  </header>

  <main class="wrap">
    <section class="hero">
      <div class="pill">LIVE TIMESTAMPED SEC EDGAR AUDIT TRAIL · UPDATED {html.escape(updated_utc)}</div>
      <h1>Real-Time SEC 8-K, Form 4 &amp; 13D Catalysts—Scored in Seconds</h1>
      <p class="sub">
        Stop refreshing EDGAR manually. Our automated monitor reads primary filings and Exhibit 99.1 press releases the moment they hit SEC servers, scores materiality 1–10, and pushes structured alerts straight to Discord.
      </p>
      <div class="hero-cta">
        <a class="btn" href="{html.escape(whop_url)}">Unlock Real-Time VIP Feed</a>
        <a class="btn btn-outline" href="#audit-log">Inspect {len(triggered_rows)} Logged Alerts</a>
      </div>
    </section>

    <section class="stats" aria-label="Verified bot statistics">
      <div class="stat">
        <div class="stat-label">SEC Filings Analyzed</div>
        <div class="stat-val">{total_analyzed}</div>
      </div>
      <div class="stat">
        <div class="stat-label">Alerts Triggered (&ge;7/10)</div>
        <div class="stat-val">{len(triggered_rows)}</div>
      </div>
      <div class="stat">
        <div class="stat-label">High-Conviction (&ge;8/10)</div>
        <div class="stat-val">{len(high_conviction)}</div>
      </div>
      <div class="stat">
        <div class="stat-label">Bullish / Bearish Split</div>
        <div class="stat-val">{bullish_count} / {bearish_count}</div>
      </div>
    </section>

    <section id="audit-log" class="section">
      <div class="section-head">
        <div>
          <h2>Public Verifiable Alert Log</h2>
          <p style="margin:4px 0 0;color:var(--muted);font-size:0.92rem;">
            Every row links directly to the official SEC EDGAR filing. Paper-trade tracker logged {paper_stats['total_logged']} evaluations ({paper_stats['submitted']} simulated fills).
          </p>
        </div>
        <div class="controls">
          <button class="chip active" data-filter="all" type="button">All</button>
          <button class="chip" data-filter="bullish" type="button">Bullish</button>
          <button class="chip" data-filter="bearish" type="button">Bearish</button>
          <button class="chip" data-filter="high" type="button">Score 8+</button>
          <input id="searchBox" type="search" placeholder="Search ticker or company..." aria-label="Search ticker or company" />
        </div>
      </div>

      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>UTC Time</th>
              <th>Score</th>
              <th>Sentiment</th>
              <th>Ticker / Company</th>
              <th>Form &amp; Event</th>
              <th>Plain-English Catalyst</th>
              <th>Source</th>
            </tr>
          </thead>
          <tbody id="alertRows"></tbody>
        </table>
      </div>
    </section>

    <section id="pricing" class="section">
      <h2>Simple Recurring Access (Managed via Whop)</h2>
      <p style="color:var(--muted);margin-top:6px;">Instant Discord role provisioning. Cancel anytime in 1 click. Zero phone calls.</p>
      <div class="pricing-grid">
        <div class="card">
          <div>
            <h3>Free Preview</h3>
            <div class="price">$0 <span>/ mo</span></div>
            <ul>
              <li>Public 30-day verified EDGAR audit log</li>
              <li>Teaser alerts on select 8+/10 filings in Discord</li>
              <li>Direct SEC EDGAR links for self-research</li>
            </ul>
          </div>
          <a class="btn btn-outline" href="{html.escape(whop_free_url)}">Join Free Preview</a>
        </div>

        <div class="card featured">
          <div>
            <h3>Pro Real-Time</h3>
            <div class="price">$49 <span>/ mo</span></div>
            <ul>
              <li>Instant real-time 8-K + Exhibit 99.1 Discord alerts</li>
              <li>Full AI materiality score (7–10) &amp; sentiment read</li>
              <li>Plain-English summary + "Why Traders Care" note</li>
              <li>Full downloadable 30-day CSV audit log</li>
            </ul>
          </div>
          <a class="btn" href="{html.escape(whop_pro_url)}">Start Pro ($49/mo)</a>
        </div>

        <div class="card">
          <div>
            <h3>VIP All-Access</h3>
            <div class="price">$99 <span>/ mo</span></div>
            <ul>
              <li>Everything in Pro Real-Time</li>
              <li>Dedicated <strong>Form 4 Insider Buys</strong> channel</li>
              <li>Dedicated <strong>Schedule 13D Activist</strong> channel</li>
              <li>Priority high-conviction (&ge;8/10) ping alerts</li>
            </ul>
          </div>
          <a class="btn" href="{html.escape(whop_vip_url)}">Start VIP ($99/mo)</a>
        </div>
      </div>
    </section>

    <div class="disclaimer">
      <strong>Disclaimer:</strong> {html.escape(EDUCATIONAL_DISCLAIMER)} Past filing materiality scores or paper-trade simulations do not guarantee future market performance.
    </div>
  </main>

  <script>
    const ALERTS = {alerts_json};
    const tbody = document.getElementById("alertRows");
    const searchBox = document.getElementById("searchBox");
    const chips = document.querySelectorAll(".chip");
    let activeFilter = "all";

    function esc(s) {{
      return String(s || "").replace(/[&<>"']/g, (c) => ({{
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
      }}[c]));
    }}

    function render() {{
      const q = (searchBox.value || "").trim().toLowerCase();
      const filtered = ALERTS.filter((a) => {{
        if (activeFilter === "bullish" && a.sentiment !== "bullish") return false;
        if (activeFilter === "bearish" && a.sentiment !== "bearish") return false;
        if (activeFilter === "high" && a.score < 8) return false;
        if (q && !(a.ticker.toLowerCase().includes(q) || a.company.toLowerCase().includes(q) || a.event.toLowerCase().includes(q))) return false;
        return true;
      }});

      if (!filtered.length) {{
        tbody.innerHTML = '<tr><td colspan="7" style="text-align:center;color:#94a3b8;padding:24px;">No alerts match your filter.</td></tr>';
        return;
      }}

      tbody.innerHTML = filtered.map((a) => `
        <tr>
          <td style="white-space:nowrap;color:#94a3b8;">${{esc(a.logged_at)}}</td>
          <td class="score">${{a.score}}/10</td>
          <td><span class="badge b-${{esc(a.sentiment)}}">${{esc(a.sentiment)}}</span></td>
          <td><strong>${{esc(a.ticker)}}</strong><br /><span style="color:#94a3b8;font-size:0.82rem;">${{esc(a.company)}}</span></td>
          <td><code>${{esc(a.form)}}</code><br /><span style="color:#94a3b8;font-size:0.82rem;">${{esc(a.event)}}</span></td>
          <td class="summary-cell">${{esc(a.summary)}}</td>
          <td><a href="${{esc(a.url)}}" target="_blank" rel="noopener noreferrer">EDGAR &rarr;</a></td>
        </tr>
      `).join("");
    }}

    chips.forEach((btn) => {{
      btn.addEventListener("click", () => {{
        chips.forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        activeFilter = btn.dataset.filter;
        render();
      }});
    }});
    searchBox.addEventListener("input", render);
    render();
  </script>
</body>
</html>
"""
    settings.site_dir.mkdir(parents=True, exist_ok=True)
    index_path = settings.site_dir / "index.html"
    index_path.write_text(html_doc, encoding="utf-8")
    docs_dir = settings.project_root / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / "index.html").write_text(html_doc, encoding="utf-8")
    return index_path
