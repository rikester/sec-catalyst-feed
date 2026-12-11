"""Structured Pydantic models for SEC filings and Gemini catalyst analysis."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from .config import EDUCATIONAL_DISCLAIMER


class SecFiling(BaseModel):
    """Normalized representation of a live SEC EDGAR filing entry."""

    accession_number: str
    form_type: str
    company_name: str
    cik: str = ""
    filed_at: str = ""
    title: str = ""
    summary_text: str = ""
    filing_url: str
    primary_doc_url: str = ""
    document_snippet: str = ""
    item_codes: list[str] = Field(default_factory=list)


class CatalystAnalysis(BaseModel):
    """Structured Gemini materiality & catalyst scoring schema."""

    company_name: str = Field(description="Official company or issuer name from the filing.")
    ticker_or_cik: str = Field(
        description="Stock ticker symbol if present in the filing (e.g. AAPL), otherwise CIK (e.g. CIK 0000320193)."
    )
    event_type: str = Field(
        description=(
            "Primary catalyst category: Earnings, M&A, Contract, Offering/Dilution, "
            "Leadership, FDA/Regulatory, Guidance, Legal/Compliance, Dividend/Buyback, or Routine."
        )
    )
    materiality_score: int = Field(
        ge=1,
        le=10,
        description=(
            "Integer 1-10 rating of potential market-moving materiality. "
            "1-3 routine boilerplate/administrative, 4-6 moderate corporate update, "
            "7-8 significant catalyst, 9-10 major shock/transformational event."
        ),
    )
    sentiment: Literal["bullish", "bearish", "neutral"] = Field(
        description="Directional market read of the filing: bullish, bearish, or neutral."
    )
    plain_english_summary: str = Field(
        description="Clear 2-3 sentence plain-English summary of what happened, citing concrete figures or facts from the text."
    )
    why_traders_care: str = Field(
        description="Concise 1-2 sentence explanation of why equity traders or investors watch this event type and specific detail."
    )
    disclaimer: str = Field(
        default=EDUCATIONAL_DISCLAIMER,
        description="Short disclaimer noting this is educational market data only and not financial advice.",
    )


class AlertRecord(BaseModel):
    """Full logged record combining SEC filing metadata, AI score, and delivery status."""

    logged_at_utc: str
    filed_at: str
    form_type: str
    accession_number: str
    filing_url: str
    primary_doc_url: str = ""
    analysis: CatalystAnalysis
    model_used: str
    alert_triggered: bool = False
    discord_sent: bool = False
    telegram_sent: bool = False
