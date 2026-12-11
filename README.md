# SEC EDGAR Catalyst Bot

A zero-trading-risk, real-time **SEC EDGAR** monitor that watches live **Form 8-K** (and optional **10-Q / 4 / 13D**) corporate filings, reads the actual filing text (plus Exhibit 99.1 press releases), scores market materiality (`1–10`) with **Gemini**, and delivers plain-English catalyst alerts to **Discord**, **Telegram**, and a timestamped **30-day CSV audit log**.

> **Disclaimer:** Educational market-data summaries only — not financial, legal, or investment advice. Always verify against the official SEC EDGAR filing link included in every alert.

---

## Quick Start (Windows)

1. **One-Shot Scan (double-click or terminal):**
   - Double-click **`scan.bat`**, or run:
     ```powershell
     uv run sec-catalyst-bot scan --limit 5
     ```
2. **Continuous Live Monitor (polls every 2 minutes):**
   - Double-click **`watch.bat`**, or run:
     ```powershell
     uv run sec-catalyst-bot watch --interval 120
     ```
3. **Inspect Your Outputs:**
   - `output/latest_alerts.md` — clean Markdown digest of the latest scan and 30-day alert stats.
   - `output/alert_audit_log.csv` — timestamped 30-day proof-of-record CSV of every scored filing.
   - `work/state.json` — automatic deduplication log so the same SEC filing is never alerted twice.

---

## 2-Minute Discord Webhook Setup

Want high-materiality alerts (`score >= 7`) posted straight into your Discord server?

1. Open your Discord server and right-click the channel where alerts should appear (e.g. `#sec-catalysts`).
2. Click **Edit Channel** -> **Integrations** -> **Webhooks** -> **New Webhook**.
3. Give it a name like `SEC Catalyst Bot`, then click **Copy Webhook URL**.
4. Open `.env` in this folder, paste the URL after `DISCORD_WEBHOOK_URL=`, and save:
   ```env
   DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/...
   ```
5. Run `scan.bat` (or `watch.bat`). Any filing scoring `>= MIN_ALERT_SCORE` (default `7`) will post a color-coded embed card with a direct SEC EDGAR link.

---

## Optional Telegram Bot Setup

1. Message `@BotFather` on Telegram, send `/newbot`, and copy your bot token.
2. Add the bot to your channel or group and grab your `chat_id` (e.g. `@yourchannel` or numeric group ID).
3. Add both to `.env`:
   ```env
   TELEGRAM_BOT_TOKEN=123456:ABC...
   TELEGRAM_CHAT_ID=-1001234567890
   ```

---

## Configuration (`.env`)

| Variable | Default | Description |
| :--- | :--- | :--- |
| `GEMINI_API_KEY` | *(auto-reuses `../clipping-bot/.env` if blank)* | Google AI Studio API key. Falls back to an offline keyword scorer if unset. |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Primary Gemini model with automatic failover to `gemini-4-hydrogen` and `gemini-4-argon`. |
| `SEC_USER_AGENT` | `SecCatalystBot/1.0 (contact@example.com)` | Required by SEC Fair Access policy — put your own app name & email. |
| `SEC_FORM_TYPES` | `8-K` | Comma-separated forms to monitor (e.g. `8-K,10-Q,4,13D`). |
| `MIN_ALERT_SCORE` | `7` | Minimum materiality score (`1–10`) required to push Discord/Telegram alerts. |
| `DEFAULT_SCAN_LIMIT` | `10` | Default max unseen filings scored per scan. |

---

## Useful CLI Options

```powershell
# Default command is `scan`
uv run sec-catalyst-bot --limit 5

# Monitor multiple SEC forms at once
uv run sec-catalyst-bot scan --forms 8-K,10-Q,4,13D --limit 10

# Lower alert threshold to 6+ and skip Discord/Telegram delivery
uv run sec-catalyst-bot scan --min-score 6 --no-notify

# Re-score filings even if already recorded in work/state.json
uv run sec-catalyst-bot scan --limit 3 --force

# Continuous polling every 120 seconds
uv run sec-catalyst-bot watch --interval 120
```

> **Tip:** Because `scan` is a clean one-shot command with automatic deduplication, it works seamlessly with Antigravity `/schedule` or Windows Task Scheduler.
