"""Strictly PAPER-TRADING-ONLY Alpaca bracket order engine for SEC catalyst signals.

SAFETY GUARANTEE:
- Hard-locked to https://paper-api.alpaca.markets (never connects to live trading).
- Enforces minimum materiality score, max open positions, and bracket stop-loss/take-profit.
- Logs every decision and order to output/paper_trades.csv for 30-day out-of-sample evaluation.
"""

from __future__ import annotations

import csv
import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from .config import Settings
from .models import AlertRecord

# HARD-LOCKED PAPER ENDPOINT — DO NOT CHANGE TO LIVE API
ALPACA_PAPER_BASE_URL = "https://paper-api.alpaca.markets"
ALPACA_DATA_BASE_URL = "https://data.alpaca.markets"

_TICKER_RE = re.compile(r"^[A-Z]{1,5}$")

_CSV_FIELDS = [
    "timestamp_utc",
    "accession_number",
    "symbol",
    "side",
    "score",
    "sentiment",
    "event_type",
    "qty",
    "est_price",
    "take_profit",
    "stop_loss",
    "status",
    "order_id",
    "reason",
]


@dataclass
class PaperTradeResult:
    symbol: str
    side: str
    status: str  # submitted | skipped | error | dry_run
    reason: str
    qty: int = 0
    est_price: float = 0.0
    take_profit: float = 0.0
    stop_loss: float = 0.0
    order_id: str = ""


def _normalize_ticker(raw: str) -> str | None:
    cleaned = (raw or "").strip().upper()
    if cleaned.startswith("$"):
        cleaned = cleaned[1:]
    if cleaned.startswith("CIK") or " " in cleaned or not _TICKER_RE.match(cleaned):
        return None
    return cleaned


def _append_paper_log(csv_path: Path, record: AlertRecord, res: PaperTradeResult) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not csv_path.exists() or csv_path.stat().st_size == 0
    with csv_path.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=_CSV_FIELDS)
        if write_header:
            writer.writeheader()
        writer.writerow(
            {
                "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "accession_number": record.accession_number,
                "symbol": res.symbol,
                "side": res.side,
                "score": record.analysis.materiality_score,
                "sentiment": record.analysis.sentiment,
                "event_type": record.analysis.event_type,
                "qty": res.qty,
                "est_price": f"{res.est_price:.2f}" if res.est_price else "",
                "take_profit": f"{res.take_profit:.2f}" if res.take_profit else "",
                "stop_loss": f"{res.stop_loss:.2f}" if res.stop_loss else "",
                "status": res.status,
                "order_id": res.order_id,
                "reason": res.reason,
            }
        )


class AlpacaPaperTrader:
    """Paper-only Alpaca REST client with strict risk and bracket-order guardrails."""

    def __init__(self, settings: Settings, timeout_sec: float = 15.0) -> None:
        assert "paper-api.alpaca.markets" in ALPACA_PAPER_BASE_URL, "Paper API lock violated"
        self.settings = settings
        self.timeout_sec = timeout_sec
        self.session = requests.Session()
        self.session.headers.update(
            {
                "APCA-API-KEY-ID": settings.alpaca_api_key,
                "APCA-API-SECRET-KEY": settings.alpaca_secret_key,
                "Accept": "application/json",
            }
        )

    def _get(self, base: str, path: str, params: dict[str, Any] | None = None) -> Any:
        resp = self.session.get(f"{base}{path}", params=params, timeout=self.timeout_sec)
        resp.raise_for_status()
        return resp.json()

    def _post(self, path: str, payload: dict[str, Any]) -> Any:
        resp = self.session.post(
            f"{ALPACA_PAPER_BASE_URL}{path}", json=payload, timeout=self.timeout_sec
        )
        if not resp.ok:
            detail = (resp.text or "").strip().replace("\n", " ")[:240]
            raise RuntimeError(f"HTTP {resp.status_code} on {path}: {detail}")
        return resp.json()

    def get_clock(self) -> dict[str, Any]:
        return self._get(ALPACA_PAPER_BASE_URL, "/v2/clock")

    def get_account(self) -> dict[str, Any]:
        return self._get(ALPACA_PAPER_BASE_URL, "/v2/account")

    def get_positions(self) -> list[dict[str, Any]]:
        return self._get(ALPACA_PAPER_BASE_URL, "/v2/positions")

    def get_recent_orders(self, limit: int = 10) -> list[dict[str, Any]]:
        return self._get(
            ALPACA_PAPER_BASE_URL,
            "/v2/orders",
            params={"status": "all", "limit": limit, "direction": "desc"},
        )

    def get_latest_price(self, symbol: str) -> float:
        data = self._get(
            ALPACA_DATA_BASE_URL,
            f"/v2/stocks/{symbol}/trades/latest",
            params={"feed": "iex"},
        )
        trade = data.get("trade") or {}
        price = float(trade.get("p") or 0.0)
        if price <= 0:
            raise ValueError(f"No latest IEX trade price returned for {symbol}")
        return price

    def evaluate_and_trade(self, record: AlertRecord, *, dry_run: bool = False) -> PaperTradeResult:
        """Evaluate a scored SEC catalyst alert and optionally submit a PAPER bracket order."""
        analysis = record.analysis
        symbol = _normalize_ticker(analysis.ticker_or_cik)
        if not symbol:
            return PaperTradeResult(
                symbol=analysis.ticker_or_cik,
                side="",
                status="skipped",
                reason="No tradable US ticker symbol (CIK-only filing).",
            )

        if analysis.materiality_score < self.settings.paper_min_score:
            return PaperTradeResult(
                symbol=symbol,
                side="",
                status="skipped",
                reason=f"Score {analysis.materiality_score} < paper_min_score ({self.settings.paper_min_score}).",
            )

        if analysis.sentiment == "bullish":
            side = "buy"
        elif analysis.sentiment == "bearish" and self.settings.paper_allow_shorts:
            side = "sell"
        else:
            return PaperTradeResult(
                symbol=symbol,
                side="",
                status="skipped",
                reason=f"Sentiment '{analysis.sentiment}' not enabled (long-only mode).",
            )

        if not self.settings.has_alpaca_paper_keys:
            res = PaperTradeResult(
                symbol=symbol,
                side=side,
                status="dry_run",
                reason="Eligible signal, but ALPACA_API_KEY / ALPACA_SECRET_KEY not set in .env yet.",
            )
            _append_paper_log(self.settings.paper_trades_csv_file, record, res)
            return res

        try:
            if not dry_run:
                clock = self.get_clock()
                if not clock.get("is_open"):
                    res = PaperTradeResult(
                        symbol=symbol,
                        side=side,
                        status="skipped",
                        reason="US market closed (Alpaca /v2/clock is_open=false); skipped bracket market order.",
                    )
                    _append_paper_log(self.settings.paper_trades_csv_file, record, res)
                    return res

            positions = self.get_positions()
            held_symbols = {str(p.get("symbol", "")).upper() for p in positions}
            if symbol in held_symbols:
                res = PaperTradeResult(
                    symbol=symbol,
                    side=side,
                    status="skipped",
                    reason=f"Already holding open paper position in {symbol}.",
                )
                _append_paper_log(self.settings.paper_trades_csv_file, record, res)
                return res

            if len(positions) >= self.settings.paper_max_positions:
                res = PaperTradeResult(
                    symbol=symbol,
                    side=side,
                    status="skipped",
                    reason=f"Reached paper_max_positions cap ({self.settings.paper_max_positions}).",
                )
                _append_paper_log(self.settings.paper_trades_csv_file, record, res)
                return res

            asset = self._get(ALPACA_PAPER_BASE_URL, f"/v2/assets/{symbol}")
            if not asset.get("tradable") or asset.get("status") != "active":
                res = PaperTradeResult(
                    symbol=symbol,
                    side=side,
                    status="skipped",
                    reason=f"{symbol} is not active/tradable on Alpaca.",
                )
                _append_paper_log(self.settings.paper_trades_csv_file, record, res)
                return res
            if side == "sell" and not asset.get("shortable"):
                res = PaperTradeResult(
                    symbol=symbol,
                    side=side,
                    status="skipped",
                    reason=f"{symbol} is not shortable on Alpaca.",
                )
                _append_paper_log(self.settings.paper_trades_csv_file, record, res)
                return res

            price = self.get_latest_price(symbol)
            qty = int(self.settings.paper_notional_usd // price)
            if qty < 1:
                if price <= self.settings.paper_notional_usd * 2.0:
                    qty = 1
                else:
                    res = PaperTradeResult(
                        symbol=symbol,
                        side=side,
                        status="skipped",
                        est_price=price,
                        reason=f"Share price ${price:.2f} exceeds 2x paper_notional_usd (${self.settings.paper_notional_usd:.0f}).",
                    )
                    _append_paper_log(self.settings.paper_trades_csv_file, record, res)
                    return res

            tp_mult = 1.0 + (self.settings.paper_take_profit_pct / 100.0)
            sl_mult = 1.0 - (self.settings.paper_stop_loss_pct / 100.0)
            if side == "buy":
                tp_price = max(round(price * tp_mult, 2), math.ceil((price + 0.01) * 100.0) / 100.0)
                sl_price = min(round(price * sl_mult, 2), math.floor((price - 0.01) * 100.0) / 100.0)
            else:
                tp_price = min(round(price * sl_mult, 2), math.floor((price - 0.01) * 100.0) / 100.0)
                sl_price = max(round(price * tp_mult, 2), math.ceil((price + 0.01) * 100.0) / 100.0)
            if tp_price <= 0 or sl_price <= 0:
                res = PaperTradeResult(
                    symbol=symbol,
                    side=side,
                    status="skipped",
                    est_price=price,
                    reason=f"Computed invalid bracket prices (TP=${tp_price:.2f}, SL=${sl_price:.2f}).",
                )
                _append_paper_log(self.settings.paper_trades_csv_file, record, res)
                return res

            if dry_run:
                res = PaperTradeResult(
                    symbol=symbol,
                    side=side,
                    status="dry_run",
                    qty=qty,
                    est_price=price,
                    take_profit=tp_price,
                    stop_loss=sl_price,
                    reason="Dry-run mode: bracket order validated but not submitted.",
                )
                _append_paper_log(self.settings.paper_trades_csv_file, record, res)
                return res

            order_payload = {
                "symbol": symbol,
                "qty": str(qty),
                "side": side,
                "type": "market",
                "time_in_force": "gtc",
                "order_class": "bracket",
                "take_profit": {"limit_price": f"{tp_price:.2f}"},
                "stop_loss": {"stop_price": f"{sl_price:.2f}"},
            }
            order = self._post("/v2/orders", order_payload)
            res = PaperTradeResult(
                symbol=symbol,
                side=side,
                status="submitted",
                qty=qty,
                est_price=price,
                take_profit=tp_price,
                stop_loss=sl_price,
                order_id=str(order.get("id") or ""),
                reason=f"PAPER bracket order submitted ({order.get('status', 'accepted')}).",
            )
            _append_paper_log(self.settings.paper_trades_csv_file, record, res)
            return res

        except Exception as exc:
            res = PaperTradeResult(
                symbol=symbol,
                side=side,
                status="error",
                reason=f"Alpaca paper error: {exc}",
            )
            _append_paper_log(self.settings.paper_trades_csv_file, record, res)
            return res


def render_paper_status(settings: Settings, console: Console) -> int:
    """Display live Alpaca Paper account balance, open positions, and recent orders."""
    if not settings.has_alpaca_paper_keys:
        console.print(
            Panel.fit(
                "[bold yellow]Alpaca Paper Keys Not Configured Yet[/bold yellow]\n\n"
                "1. Open [underline]https://app.alpaca.markets/paper/dashboard/overview[/underline]\n"
                "2. In the right panel under [bold]API Keys[/bold], click [bold]Generate New Key[/bold] (make sure you are in [bold]Paper[/bold] mode!)\n"
                "3. Paste both values into [bold]sec-catalyst-bot/.env[/bold]:\n"
                "   [cyan]ALPACA_API_KEY=PK...[/cyan]\n"
                "   [cyan]ALPACA_SECRET_KEY=...[/cyan]\n"
                "4. Re-run [bold]paper-status.bat[/bold] to verify your $100,000 Paper account!",
                border_style="yellow",
            )
        )
        return 0

    trader = AlpacaPaperTrader(settings)
    try:
        acct = trader.get_account()
        positions = trader.get_positions()
        orders = trader.get_recent_orders(limit=10)
    except Exception as exc:
        console.print(f"[bold red]Failed to connect to Alpaca Paper API:[/bold red] {exc}")
        return 1

    equity = float(acct.get("equity") or 0.0)
    cash = float(acct.get("cash") or 0.0)
    buying_power = float(acct.get("buying_power") or 0.0)
    last_equity = float(acct.get("last_equity") or equity)
    day_pl = equity - last_equity
    day_pct = (day_pl / last_equity * 100.0) if last_equity else 0.0
    pl_color = "green" if day_pl >= 0 else "red"

    console.print(
        Panel.fit(
            f"[bold cyan]Alpaca PAPER Trading Account[/bold cyan] [dim]({ALPACA_PAPER_BASE_URL})[/dim]\n"
            f"Status: [bold green]{acct.get('status')}[/bold green] | "
            f"Equity: [bold]${equity:,.2f}[/bold] | "
            f"Cash: [bold]${cash:,.2f}[/bold] | "
            f"Buying Power: [bold]${buying_power:,.2f}[/bold]\n"
            f"Today's P&L: [{pl_color}]${day_pl:+,.2f} ({day_pct:+.2f}%)[/{pl_color}] | "
            f"Guardrails: score >= {settings.paper_min_score}, ${settings.paper_notional_usd:.0f}/trade, "
            f"+{settings.paper_take_profit_pct:.1f}% TP / -{settings.paper_stop_loss_pct:.1f}% SL, "
            f"max {settings.paper_max_positions} positions",
            border_style="cyan",
        )
    )

    pos_table = Table(title=f"Open Paper Positions ({len(positions)})", show_lines=True)
    pos_table.add_column("Symbol", style="cyan")
    pos_table.add_column("Qty", justify="right")
    pos_table.add_column("Avg Entry", justify="right")
    pos_table.add_column("Current", justify="right")
    pos_table.add_column("Unrealized P&L", justify="right")
    for p in positions:
        upl = float(p.get("unrealized_pl") or 0.0)
        uplpc = float(p.get("unrealized_plpc") or 0.0) * 100.0
        c = "green" if upl >= 0 else "red"
        pos_table.add_row(
            str(p.get("symbol")),
            str(p.get("qty")),
            f"${float(p.get('avg_entry_price') or 0):.2f}",
            f"${float(p.get('current_price') or 0):.2f}",
            f"[{c}]${upl:+,.2f} ({uplpc:+.2f}%)[/{c}]",
        )
    console.print(pos_table)

    ord_table = Table(title=f"Recent Paper Orders ({len(orders)})", show_lines=True)
    ord_table.add_column("Symbol", style="cyan")
    ord_table.add_column("Side")
    ord_table.add_column("Qty", justify="right")
    ord_table.add_column("Type")
    ord_table.add_column("Status", style="yellow")
    ord_table.add_column("Submitted At", style="dim")
    for o in orders:
        ord_table.add_row(
            str(o.get("symbol")),
            str(o.get("side", "")).upper(),
            str(o.get("qty") or o.get("notional") or ""),
            str(o.get("type", "")),
            str(o.get("status", "")),
            str(o.get("submitted_at", ""))[:19],
        )
    console.print(ord_table)
    return 0
