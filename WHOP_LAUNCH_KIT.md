# Track 1: SEC Catalyst Feed — \$0 Whop + Discord Launch Kit

Everything needed to turn `sec-catalyst-bot` into a faceless, \$0/mo recurring subscription product targeting **\$49/mo Pro** and **\$99/mo VIP** tiers.

## 1. Discord Server Channel Structure (\$0)
Create these channels in your Discord server:
- **PUBLIC / FREE TIER**
  - `#welcome-and-disclaimer` — Read-only educational disclaimer + link to your live GitHub Pages track record.
  - `#free-catalyst-preview` — Create a webhook → paste into `.env` as `DISCORD_FREE_WEBHOOK_URL`. Automatically posts teaser cards for `>= 8/10` filings with a CTA to upgrade on Whop.
- **PRO ROLE (\$49/mo — auto-assigned by Whop)**
  - `#vip-realtime-8k` — Create a webhook → paste into `.env` as `DISCORD_WEBHOOK_URL` (your existing webhook works here).
- **VIP ROLE (\$99/mo — auto-assigned by Whop)**
  - `#vip-insider-form4` — Create a webhook → paste into `.env` as `DISCORD_VIP_FORM4_WEBHOOK_URL`.
  - `#vip-13d-activists` — Create a webhook → paste into `.env` as `DISCORD_VIP_13D_WEBHOOK_URL`.

Update `.env` to monitor all three forms:
```env
SEC_FORM_TYPES=8-K,4,SC 13D
MIN_ALERT_SCORE=7
FREE_TEASER_MIN_SCORE=8
WHOP_CHECKOUT_URL=https://whop.com/your-store-slug/
```

## 2. Whop Storefront Copy (\$0 setup, \$0/mo — Whop only takes a % on sales)
1. Go to [whop.com](https://whop.com) → Create a free Seller account → Connect your Discord server.
2. Create **3 Access Passes** linked to your Discord roles:
   - **Free Preview** (\$0/mo) → Grants `Free` role (`#free-catalyst-preview`)
   - **Pro Real-Time** (\$49/mo) → Grants `Pro` role (`#vip-realtime-8k`)
   - **VIP All-Access** (\$99/mo) → Grants `VIP` role (`#vip-realtime-8k`, `#vip-insider-form4`, `#vip-13d-activists`)
3. Paste this copy into your Whop product description:

> **Headline:** Real-Time SEC EDGAR Catalyst Feed (8-K, Form 4 Insider Buys & 13D Activist Filings)
>
> **Description:**
> Stop digging through raw SEC filings after the move already happened. Our automated EDGAR monitor scans official SEC filings continuously, reads Exhibit 99.1 press releases, scores materiality from 1–10 with AI, and delivers plain-English alerts to Discord in seconds.
>
> **What You Get:**
> - **Instant 8-K Materiality Alerts:** Offerings/dilution, M&A, major contracts, FDA/regulatory updates, guidance, and leadership shocks.
> - **Form 4 Insider Buys (VIP):** Track executive open-market purchases in real time.
> - **Schedule 13D Activist Stakes (VIP):** Catch 5%+ activist disclosures immediately.
> - **100% Verifiable Audit Trail:** Every alert includes the official SEC EDGAR link and is logged publicly.
>
> *Disclaimer: Educational market-data summaries only — not financial, legal, or investment advice.*

## 3. Free Public Track-Record Site (\$0 via GitHub Pages)
Every time `sec-catalyst-bot` runs a scan (or when you run `uv run sec-catalyst-bot build-site`), it automatically regenerates `site/index.html` from your live `output/alert_audit_log.csv`.
1. Create a free public GitHub repo (e.g., `sec-catalyst-feed`).
2. Push `site/index.html` to `main` (or `docs/index.html`).
3. In GitHub repo **Settings → Pages**, enable GitHub Pages from `main`.
4. Link your live GitHub Pages URL inside your Whop listing and `#welcome-and-disclaimer` channel so traders can inspect your timestamped history before subscribing.
