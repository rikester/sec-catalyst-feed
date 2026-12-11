"""Configuration loader with safe .env fallback (never logs or prints secrets)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values, load_dotenv

DEFAULT_MODELS: tuple[str, ...] = (
    "gemini-3.5-flash-lite",
    "gemini-4-hydrogen",
    "gemini-4-argon",
)

EDUCATIONAL_DISCLAIMER = (
    "Educational market-data summary only — not financial, legal, or investment advice. "
    "Always verify against the official SEC EDGAR filing."
)


def find_project_root() -> Path:
    """Resolve the sec-catalyst-bot project root directory."""
    # src/sec_catalyst_bot/config.py -> parents[2] == project root
    return Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    project_root: Path
    work_dir: Path
    output_dir: Path
    site_dir: Path
    state_file: Path
    audit_csv_file: Path
    latest_md_file: Path
    paper_trades_csv_file: Path
    gemini_api_key: str
    gemini_models: tuple[str, ...]
    sec_user_agent: str
    sec_form_types: tuple[str, ...]
    min_alert_score: int
    default_scan_limit: int
    discord_webhook_url: str
    discord_vip_form4_webhook_url: str
    discord_vip_13d_webhook_url: str
    discord_free_webhook_url: str
    free_teaser_min_score: int
    whop_checkout_url: str
    whop_free_url: str
    whop_pro_url: str
    whop_vip_url: str
    telegram_bot_token: str
    telegram_chat_id: str
    alpaca_api_key: str
    alpaca_secret_key: str
    alpaca_paper_enabled: bool
    paper_min_score: int
    paper_notional_usd: float
    paper_max_positions: int
    paper_take_profit_pct: float
    paper_stop_loss_pct: float
    paper_allow_shorts: bool

    @property
    def has_gemini_key(self) -> bool:
        return bool(self.gemini_api_key.strip())

    @property
    def has_discord(self) -> bool:
        return bool(
            self.discord_webhook_url.strip()
            or self.discord_vip_form4_webhook_url.strip()
            or self.discord_vip_13d_webhook_url.strip()
            or self.discord_free_webhook_url.strip()
        )

    @property
    def has_telegram(self) -> bool:
        return bool(self.telegram_bot_token.strip() and self.telegram_chat_id.strip())

    @property
    def has_alpaca_paper_keys(self) -> bool:
        return bool(self.alpaca_api_key.strip() and self.alpaca_secret_key.strip())


def _parse_float(value: str | None, default: float, minimum: float = 0.1, maximum: float = 100000.0) -> float:
    if not value:
        return default
    try:
        parsed = float(value.strip())
    except ValueError:
        return default
    return max(minimum, min(maximum, parsed))


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: str | None, default: int, minimum: int = 1, maximum: int = 100) -> int:
    if not value:
        return default
    try:
        parsed = int(value.strip())
    except ValueError:
        return default
    return max(minimum, min(maximum, parsed))


def _resolve_gemini_api_key(project_root: Path) -> str:
    """Load GEMINI_API_KEY from environment/project .env, falling back to ../clipping-bot/.env."""
    key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if key:
        return key

    fallback_env = project_root.parent / "clipping-bot" / ".env"
    if fallback_env.is_file():
        values = dotenv_values(fallback_env)
        fallback_key = (values.get("GEMINI_API_KEY") or "").strip()
        if fallback_key:
            return fallback_key

    return ""


def _resolve_model_chain(preferred_model: str) -> tuple[str, ...]:
    preferred = preferred_model.strip()
    chain: list[str] = []
    if preferred and not any(
        preferred.startswith(legacy) for legacy in ("gemini-2.5", "gemini-2.0", "gemini-1.5")
    ):
        chain.append(preferred)
    for model in DEFAULT_MODELS:
        if model not in chain:
            chain.append(model)
    return tuple(chain)


def load_settings(project_root: Path | None = None) -> Settings:
    """Load settings from project_root/.env with safe fallback for GEMINI_API_KEY."""
    root = project_root or find_project_root()
    env_path = root / ".env"
    if env_path.is_file():
        load_dotenv(env_path, override=False)

    work_dir = root / "work"
    output_dir = root / "output"
    site_dir = root / "site"
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    site_dir.mkdir(parents=True, exist_ok=True)

    raw_forms = os.getenv("SEC_FORM_TYPES", "8-K")
    forms = tuple(f.strip().upper() for f in raw_forms.split(",") if f.strip()) or ("8-K",)

    user_agent = (
        os.getenv("SEC_USER_AGENT") or "SecCatalystBot/1.0 (contact@example.com)"
    ).strip()
    if not user_agent:
        user_agent = "SecCatalystBot/1.0 (contact@example.com)"

    return Settings(
        project_root=root,
        work_dir=work_dir,
        output_dir=output_dir,
        site_dir=site_dir,
        state_file=work_dir / "state.json",
        audit_csv_file=output_dir / "alert_audit_log.csv",
        latest_md_file=output_dir / "latest_alerts.md",
        paper_trades_csv_file=output_dir / "paper_trades.csv",
        gemini_api_key=_resolve_gemini_api_key(root),
        gemini_models=_resolve_model_chain(os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")),
        sec_user_agent=user_agent,
        sec_form_types=forms,
        min_alert_score=_parse_int(os.getenv("MIN_ALERT_SCORE"), default=7, minimum=1, maximum=10),
        default_scan_limit=_parse_int(
            os.getenv("DEFAULT_SCAN_LIMIT"), default=10, minimum=1, maximum=100
        ),
        discord_webhook_url=(os.getenv("DISCORD_WEBHOOK_URL") or "").strip(),
        discord_vip_form4_webhook_url=(os.getenv("DISCORD_VIP_FORM4_WEBHOOK_URL") or "").strip(),
        discord_vip_13d_webhook_url=(os.getenv("DISCORD_VIP_13D_WEBHOOK_URL") or "").strip(),
        discord_free_webhook_url=(os.getenv("DISCORD_FREE_WEBHOOK_URL") or "").strip(),
        free_teaser_min_score=_parse_int(
            os.getenv("FREE_TEASER_MIN_SCORE"), default=8, minimum=1, maximum=10
        ),
        whop_checkout_url=(os.getenv("WHOP_CHECKOUT_URL") or "").strip(),
        whop_free_url=(os.getenv("WHOP_FREE_URL") or os.getenv("WHOP_CHECKOUT_URL") or "").strip(),
        whop_pro_url=(os.getenv("WHOP_PRO_URL") or os.getenv("WHOP_CHECKOUT_URL") or "").strip(),
        whop_vip_url=(os.getenv("WHOP_VIP_URL") or os.getenv("WHOP_CHECKOUT_URL") or "").strip(),
        telegram_bot_token=(os.getenv("TELEGRAM_BOT_TOKEN") or "").strip(),
        telegram_chat_id=(os.getenv("TELEGRAM_CHAT_ID") or "").strip(),
        alpaca_api_key=(os.getenv("ALPACA_API_KEY") or "").strip(),
        alpaca_secret_key=(os.getenv("ALPACA_SECRET_KEY") or "").strip(),
        alpaca_paper_enabled=_parse_bool(os.getenv("ALPACA_PAPER_ENABLED"), default=True),
        paper_min_score=_parse_int(os.getenv("PAPER_MIN_SCORE"), default=8, minimum=1, maximum=10),
        paper_notional_usd=_parse_float(os.getenv("PAPER_NOTIONAL_USD"), default=500.0, minimum=50.0, maximum=10000.0),
        paper_max_positions=_parse_int(os.getenv("PAPER_MAX_POSITIONS"), default=5, minimum=1, maximum=25),
        paper_take_profit_pct=_parse_float(os.getenv("PAPER_TAKE_PROFIT_PCT"), default=4.0, minimum=0.5, maximum=50.0),
        paper_stop_loss_pct=_parse_float(os.getenv("PAPER_STOP_LOSS_PCT"), default=2.0, minimum=0.5, maximum=25.0),
        paper_allow_shorts=_parse_bool(os.getenv("PAPER_ALLOW_SHORTS"), default=False),
    )
