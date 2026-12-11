"""Gemini Interactions API structured catalyst scorer with failover and offline fallback."""

from __future__ import annotations

import json
import re
from typing import Any

from google import genai
from pydantic import ValidationError

from .config import EDUCATIONAL_DISCLAIMER, Settings
from .models import CatalystAnalysis, SecFiling

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)

# Transient error indicators that trigger instant failover to the next model
_TRANSIENT_MARKERS = (
    "503",
    "429",
    "500",
    "504",
    "timeout",
    "timed out",
    "unavailable",
    "resource_exhausted",
    "rate limit",
    "overloaded",
    "connection",
)


def _build_prompt(filing: SecFiling) -> str:
    items_str = ", ".join(filing.item_codes) if filing.item_codes else "Not listed"
    snippet = filing.document_snippet or filing.summary_text or "(No document body extracted)"
    return f"""You are a disciplined equity market-structure and SEC filing analyst.
Analyze the following live SEC EDGAR filing and score its potential market-moving materiality.

STRICT RULES:
- Base your answer ONLY on the filing metadata and text below. Do NOT invent numbers, tickers, or deals.
- Extract the trading symbol/ticker if clearly shown on the filing cover page; otherwise use "CIK {filing.cik or 'Unknown'}".
- Choose one clear event_type from: Earnings, M&A, Contract, Offering/Dilution, Leadership, FDA/Regulatory, Guidance, Legal/Compliance, Dividend/Buyback, Routine.
- Score materiality_score from 1 to 10:
  - 1-3: Routine compliance, minor bylaws/annual meeting vote, boilerplate Item 7.01 slide deck notice, routine officer grant.
  - 4-6: Moderate update (board change, credit facility tweak, standard earnings date/preliminary note, minor contract).
  - 7-8: High-materiality catalyst (earnings beat/miss, major contract, equity offering/dilution, CEO/CFO departure, guidance raise/cut, FDA update).
  - 9-10: Major shock or transformational event (acquisition/buyout, bankruptcy/delisting, pivotal FDA approval/CRL, massive restatement, sudden CEO termination).
- Keep plain_english_summary to 2-3 crisp sentences with concrete facts/figures from the filing.
- Keep why_traders_care to 1-2 crisp sentences explaining the market mechanism (e.g., share dilution, revenue surprise, deal premium, governance risk).
- Set disclaimer to: "{EDUCATIONAL_DISCLAIMER}"

FILING METADATA:
- Form Type: {filing.form_type}
- Company Name: {filing.company_name}
- CIK: {filing.cik or 'Unknown'}
- Filed At: {filing.filed_at}
- Accession Number: {filing.accession_number}
- Detected Item Codes: {items_str}
- Feed Summary: {filing.summary_text[:600]}

FILING TEXT EXCERPT:
{snippet}
"""


def _extract_json_payload(raw_text: str) -> str:
    cleaned = raw_text.strip()
    match = _JSON_BLOCK_RE.search(cleaned)
    if match:
        return match.group(1).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        return cleaned[start : end + 1]
    return cleaned


def _is_transient_error(exc: Exception) -> bool:
    text = f"{type(exc).__name__}: {exc}".lower()
    return any(marker in text for marker in _TRANSIENT_MARKERS)


def _offline_heuristic_score(filing: SecFiling) -> CatalystAnalysis:
    """Clean zero-dependency fallback scorer when no Gemini API key is set or API is unreachable."""
    combined = f"{filing.title}\n{filing.summary_text}\n{filing.document_snippet}".lower()
    items = set(filing.item_codes)

    event_type = "Routine"
    score = 3
    sentiment: str = "neutral"
    why = "Routine SEC disclosure; traders typically monitor only for unexpected footnotes or follow-on filings."

    if "2.01" in items or any(k in combined for k in ("merger agreement", "acquisition of", "definitive agreement to acquire", "tender offer")):
        event_type = "M&A"
        score = 8
        sentiment = "bullish"
        why = "M&A transactions directly reprice equity value via deal premiums, strategic synergies, or merger arbitrage spreads."
    elif any(k in combined for k in ("fda", "complete response letter", "phase 3", "clinical trial", "breakthrough therapy", "nda ", "bla ")):
        event_type = "FDA/Regulatory"
        score = 8
        sentiment = "bearish" if "complete response letter" in combined or "clinical hold" in combined else "bullish"
        why = "Regulatory and clinical milestones often drive large single-session repricing in healthcare and biotech equities."
    elif "3.02" in items or any(k in combined for k in ("underwriting agreement", "public offering", "registered direct", "at-the-market", "convertible notes", "warrants")):
        event_type = "Offering/Dilution"
        score = 7
        sentiment = "bearish"
        why = "New share issuances, warrants, or convertible offerings increase share count and often create near-term supply overhang."
    elif "2.02" in items or any(k in combined for k in ("results of operations", "financial results", "quarterly earnings", "net revenue")):
        event_type = "Earnings"
        score = 7
        sentiment = "neutral"
        why = "Earnings disclosures update revenue, margin, and cash-flow trajectories that anchor valuation multiples."
    elif "5.02" in items or any(k in combined for k in ("chief executive officer", "chief financial officer", "resigned as", "appointed as")):
        event_type = "Leadership"
        score = 6
        sentiment = "neutral"
        why = "C-suite transitions can signal strategic pivots, governance changes, or operational uncertainty."
    elif "1.01" in items or "material definitive agreement" in combined:
        event_type = "Contract"
        score = 6
        sentiment = "bullish"
        why = "Material agreements can alter future revenue visibility, financing capacity, or strategic partnerships."
    elif "1.03" in items or "3.01" in items or any(k in combined for k in ("bankruptcy", "delisting", "nasdaq deficiency", "non-reliance")):
        event_type = "Legal/Compliance"
        score = 8
        sentiment = "bearish"
        why = "Delisting notices, restatements, or insolvency filings introduce severe downside and liquidity risk."

    ticker_match = re.search(r"\b(?:trading symbol|ticker)[:\s]+([A-Z]{1,5})\b", filing.document_snippet, re.IGNORECASE)
    ticker_or_cik = ticker_match.group(1).upper() if ticker_match else (f"CIK {filing.cik}" if filing.cik else "Unknown")
    items_label = f" (Items {', '.join(filing.item_codes)})" if filing.item_codes else ""

    summary = (
        f"{filing.company_name} filed a Form {filing.form_type}{items_label} with the SEC EDGAR database. "
        f"Offline keyword analysis categorized this update under {event_type}. "
        f"Review the primary filing directly for exact financial terms and context."
    )

    return CatalystAnalysis(
        company_name=filing.company_name,
        ticker_or_cik=ticker_or_cik,
        event_type=event_type,
        materiality_score=score,
        sentiment=sentiment,  # type: ignore[arg-type]
        plain_english_summary=summary,
        why_traders_care=why,
        disclaimer=EDUCATIONAL_DISCLAIMER,
    )


class CatalystScorer:
    """Scores SEC filings using the current google-genai Interactions API."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client: Any | None = None
        if settings.has_gemini_key:
            self._client = genai.Client(
                api_key=settings.gemini_api_key,
                http_options={"timeout": 30_000},
            )

    def score(self, filing: SecFiling) -> tuple[CatalystAnalysis, str]:
        """Score a filing and return (CatalystAnalysis, model_used)."""
        if self._client is None:
            return _offline_heuristic_score(filing), "offline-heuristic"

        prompt = _build_prompt(filing)
        schema = CatalystAnalysis.model_json_schema()
        last_error: str = ""

        for model in self.settings.gemini_models:
            try:
                interaction = self._client.interactions.create(
                    model=model,
                    input=prompt,
                    response_format={
                        "type": "text",
                        "mime_type": "application/json",
                        "schema": schema,
                    },
                )
                raw_text = (getattr(interaction, "output_text", None) or "").strip()
                if not raw_text:
                    raise RuntimeError(f"Empty output_text from {model}")

                payload = _extract_json_payload(raw_text)
                analysis = CatalystAnalysis.model_validate_json(payload)
                if not analysis.disclaimer.strip():
                    analysis = analysis.model_copy(update={"disclaimer": EDUCATIONAL_DISCLAIMER})
                return analysis, model
            except (ValidationError, json.JSONDecodeError) as exc:
                last_error = f"{model}: invalid JSON ({exc.__class__.__name__})"
                continue
            except Exception as exc:
                last_error = f"{model}: {exc.__class__.__name__}"
                if _is_transient_error(exc):
                    continue
                # Non-transient error on one model (e.g. model access): still try next model in chain
                continue

        # All Gemini models unavailable -> degrade gracefully without crashing the scan
        return _offline_heuristic_score(filing), f"offline-fallback ({last_error or 'api-error'})"
