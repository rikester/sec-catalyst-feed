"""Live SEC EDGAR Atom feed poller and primary filing text extractor."""

from __future__ import annotations

import html
import re
import time
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import parse_qs, urljoin, urlparse

import requests

from .models import SecFiling

ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}
SEC_BASE_URL = "https://www.sec.gov"
EDGAR_FEED_URL = "https://www.sec.gov/cgi-bin/browse-edgar"

# Minimum spacing between SEC HTTP requests (0.25s => max 4 req/sec, strictly <= 5 req/sec)
MIN_REQUEST_INTERVAL_SEC = 0.25

_TITLE_RE = re.compile(
    r"^(?P<form>[^\s-]+(?:-[^\s]+)?(?:/A)?)\s*-\s*(?P<company>.+?)\s*\((?P<cik>\d{6,10})\)",
    re.IGNORECASE,
)
_ACCESSION_RE = re.compile(r"\b(\d{10}-\d{2}-\d{6})\b")
_ITEM_CODE_RE = re.compile(r"\bItem\s+(\d+\.\d{2})\b", re.IGNORECASE)
_SPACE_RE = re.compile(r"[ \t\r\f\v]+")
_NEWLINE_RE = re.compile(r"\n{3,}")


class _ReadableHTMLTextParser(HTMLParser):
    """Lightweight stdlib HTML-to-text converter that skips scripts, styles, and hidden iXBRL blocks."""

    _SKIP_TAGS = {"script", "style", "noscript", "head", "svg", "ix:header", "ix:hidden"}
    _VOID_TAGS = {"br", "hr", "img", "input", "meta", "link", "area", "base", "col", "embed", "source", "track", "wbr"}
    _BLOCK_TAGS = {
        "p",
        "div",
        "tr",
        "br",
        "li",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "table",
        "section",
        "article",
        "hr",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._tag_depth = 0
        self._skip_until_depth: int | None = None
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        low = tag.lower()
        is_void = low in self._VOID_TAGS
        if not is_void:
            self._tag_depth += 1

        if self._skip_until_depth is not None:
            return

        should_skip = low in self._SKIP_TAGS or low.startswith("xbrli:")
        if not should_skip:
            for k, v in attrs:
                if k.lower() == "style" and v and "display:none" in v.replace(" ", "").lower():
                    should_skip = True
                    break

        if should_skip:
            if not is_void:
                self._skip_until_depth = self._tag_depth - 1
            return

        if low in self._BLOCK_TAGS:
            self._parts.append("\n")
        elif low in {"td", "th"}:
            self._parts.append(" | ")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skip_until_depth is not None:
            return
        low = tag.lower()
        if low in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        low = tag.lower()
        if low in self._VOID_TAGS:
            return
        self._tag_depth = max(0, self._tag_depth - 1)
        if self._skip_until_depth is not None:
            if self._tag_depth <= self._skip_until_depth:
                self._skip_until_depth = None
            return
        if low in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_until_depth is None and data:
            self._parts.append(data)

    def get_text(self) -> str:
        raw = "".join(self._parts)
        raw = html.unescape(raw).replace("\xa0", " ")
        lines = [_SPACE_RE.sub(" ", line).strip() for line in raw.splitlines()]
        cleaned = "\n".join(line for line in lines if line)
        return _NEWLINE_RE.sub("\n\n", cleaned).strip()


class _IndexTableParser(HTMLParser):
    """Parses SEC filing -index.htm document tables to find primary filing & EX-99.1 URLs."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[dict[str, str]] = []
        self._in_table = False
        self._in_tr = False
        self._in_cell = False
        self._cells: list[str] = []
        self._cell_text: list[str] = []
        self._row_href: str = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        low = tag.lower()
        if low == "table" and "tablefile" in attr_map.get("class", "").lower():
            self._in_table = True
        elif self._in_table and low == "tr":
            self._in_tr = True
            self._cells = []
            self._row_href = ""
        elif self._in_tr and low in {"td", "th"}:
            self._in_cell = True
            self._cell_text = []
        elif self._in_cell and low == "a" and not self._row_href:
            href = attr_map.get("href", "").strip()
            if href:
                self._row_href = href

    def handle_endtag(self, tag: str) -> None:
        low = tag.lower()
        if low == "table" and self._in_table:
            self._in_table = False
        elif low == "tr" and self._in_tr:
            self._in_tr = False
            if len(self._cells) >= 4 and self._row_href:
                self.rows.append(
                    {
                        "seq": self._cells[0].strip(),
                        "description": self._cells[1].strip(),
                        "document": self._cells[2].strip(),
                        "type": self._cells[3].strip(),
                        "href": self._row_href,
                    }
                )
        elif low in {"td", "th"} and self._in_cell:
            self._in_cell = False
            self._cells.append(" ".join("".join(self._cell_text).split()))

    def handle_data(self, data: str) -> None:
        if self._in_cell and data:
            self._cell_text.append(data)


def html_to_clean_text(raw_html: str) -> str:
    """Convert SEC HTML/XML filing content into clean readable text."""
    parser = _ReadableHTMLTextParser()
    parser.feed(raw_html)
    parser.close()
    text = parser.get_text()
    if text:
        return text
    # Fallback if input was plain text without HTML tags
    return _SPACE_RE.sub(" ", html.unescape(raw_html)).strip()


def _normalize_sec_doc_url(href: str, base_url: str) -> str:
    """Unwrap SEC /ix?doc=... inline XBRL viewer URLs into direct document URLs."""
    full_url = urljoin(base_url, href)
    parsed = urlparse(full_url)
    if parsed.path.lower() in {"/ix", "/ix/"}:
        qs = parse_qs(parsed.query)
        doc_path = qs.get("doc", [""])[0]
        if doc_path:
            return urljoin(SEC_BASE_URL, doc_path)
    return full_url


class EdgarClient:
    """Rate-limited SEC EDGAR client complying with SEC Fair Access rules."""

    def __init__(self, user_agent: str, timeout_sec: float = 20.0) -> None:
        self.timeout_sec = timeout_sec
        self._last_request_ts = 0.0
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": user_agent,
                "Accept-Encoding": "gzip, deflate",
                "Accept": "application/atom+xml, application/xml, text/html;q=0.9, */*;q=0.8",
            }
        )

    def _get(self, url: str, params: dict[str, str | int] | None = None) -> requests.Response:
        elapsed = time.monotonic() - self._last_request_ts
        if elapsed < MIN_REQUEST_INTERVAL_SEC:
            time.sleep(MIN_REQUEST_INTERVAL_SEC - elapsed)
        response = self.session.get(url, params=params, timeout=self.timeout_sec)
        self._last_request_ts = time.monotonic()
        response.raise_for_status()
        return response

    def fetch_recent_filings(
        self,
        form_types: tuple[str, ...] = ("8-K",),
        limit_per_form: int = 20,
    ) -> list[SecFiling]:
        """Poll SEC EDGAR Atom feed for the latest filings across configured form types."""
        filings: list[SecFiling] = []
        seen_in_batch: set[str] = set()

        for form_type in form_types:
            # SEC browse-edgar only accepts count in {10, 20, 40, 80, 100}.
            valid_counts = (10, 20, 40, 80, 100)
            count = next((c for c in valid_counts if c >= limit_per_form), 100)
            params = {
                "action": "getcurrent",
                "CIK": "",
                "type": form_type,
                "company": "",
                "dateb": "",
                "owner": "include",
                "start": 0,
                "count": count,
                "output": "atom",
            }
            resp = self._get(EDGAR_FEED_URL, params=params)
            entries = self._parse_atom_feed(resp.text, default_form=form_type)
            for filing in entries:
                if filing.accession_number in seen_in_batch:
                    continue
                seen_in_batch.add(filing.accession_number)
                filings.append(filing)

        return filings

    def _parse_atom_feed(self, xml_text: str, default_form: str) -> list[SecFiling]:
        root = ET.fromstring(xml_text)
        results: list[SecFiling] = []

        for entry in root.findall("atom:entry", ATOM_NS):
            title = (entry.findtext("atom:title", default="", namespaces=ATOM_NS) or "").strip()
            entry_id = (entry.findtext("atom:id", default="", namespaces=ATOM_NS) or "").strip()
            updated = (entry.findtext("atom:updated", default="", namespaces=ATOM_NS) or "").strip()
            summary_html = (
                entry.findtext("atom:summary", default="", namespaces=ATOM_NS) or ""
            ).strip()

            link_el = entry.find("atom:link", ATOM_NS)
            filing_url = ""
            if link_el is not None:
                filing_url = (link_el.attrib.get("href") or "").strip()
                if filing_url.startswith("/"):
                    filing_url = urljoin(SEC_BASE_URL, filing_url)

            cat_el = entry.find("atom:category", ATOM_NS)
            form_type = (
                (cat_el.attrib.get("term") if cat_el is not None else "") or default_form
            ).strip()

            summary_text = html_to_clean_text(summary_html) if summary_html else ""

            # Extract accession number from id, summary, or URL
            acc_match = (
                _ACCESSION_RE.search(entry_id)
                or _ACCESSION_RE.search(summary_text)
                or _ACCESSION_RE.search(filing_url)
            )
            if not acc_match:
                continue
            accession_number = acc_match.group(1)

            company_name = title
            cik = ""
            title_match = _TITLE_RE.match(title)
            if title_match:
                company_name = title_match.group("company").strip()
                cik = title_match.group("cik").strip()
                if not form_type:
                    form_type = title_match.group("form").strip()

            item_codes = sorted(set(_ITEM_CODE_RE.findall(summary_text)))

            results.append(
                SecFiling(
                    accession_number=accession_number,
                    form_type=form_type,
                    company_name=company_name,
                    cik=cik,
                    filed_at=updated,
                    title=title,
                    summary_text=summary_text,
                    filing_url=filing_url,
                    item_codes=item_codes,
                )
            )

        return results

    def enrich_with_document_snippet(
        self,
        filing: SecFiling,
        max_chars: int = 6500,
    ) -> SecFiling:
        """Fetch filing index and primary document text (plus EX-99.1 press release if brief)."""
        if not filing.filing_url:
            return filing

        try:
            index_resp = self._get(filing.filing_url)
        except requests.RequestException:
            return filing

        index_html = index_resp.text
        table_parser = _IndexTableParser()
        table_parser.feed(index_html)
        table_parser.close()

        primary_url = ""
        exhibit_99_url = ""
        normalized_form = filing.form_type.upper()

        for row in table_parser.rows:
            doc_name = row["document"].lower()
            row_type = row["type"].upper()
            href = row["href"]
            is_readable = doc_name.endswith((".htm", ".html", ".txt", ".xml")) or ".htm" in href.lower()
            if not is_readable:
                continue

            candidate_url = _normalize_sec_doc_url(href, filing.filing_url)
            if not primary_url and (row_type == normalized_form or row["seq"] == "1"):
                primary_url = candidate_url
            elif (
                not exhibit_99_url
                and row_type.startswith("EX-99.1")
                and (
                    doc_name.endswith((".htm", ".html", ".txt"))
                    or ".htm" in href.lower()
                    or ".txt" in href.lower()
                )
            ):
                exhibit_99_url = candidate_url

        if not primary_url and table_parser.rows:
            for row in table_parser.rows:
                if row["document"].lower().endswith((".htm", ".html", ".txt")) or ".htm" in row["href"].lower():
                    primary_url = _normalize_sec_doc_url(row["href"], filing.filing_url)
                    break

        snippet_parts: list[str] = []
        if primary_url:
            try:
                doc_resp = self._get(primary_url)
                # Guard against massive multi-MB files by slicing raw HTML first
                raw_text = doc_resp.text[:250_000]
                primary_text = html_to_clean_text(raw_text)
                if primary_text:
                    snippet_parts.append(primary_text[:4500])
            except requests.RequestException:
                pass

        # Many 8-K filings put the actual earnings/deal news inside Exhibit 99.1
        if exhibit_99_url and sum(len(p) for p in snippet_parts) < 3500:
            try:
                ex_resp = self._get(exhibit_99_url)
                ex_text = html_to_clean_text(ex_resp.text[:200_000])
                if ex_text:
                    snippet_parts.append(f"\n--- EXHIBIT 99.1 (PRESS RELEASE) ---\n{ex_text[:3000]}")
            except requests.RequestException:
                pass

        if not snippet_parts:
            fallback_text = html_to_clean_text(index_html[:100_000])
            snippet_parts.append(fallback_text[:max_chars])

        combined = "\n".join(snippet_parts).strip()[:max_chars]
        item_codes = sorted(set(filing.item_codes) | set(_ITEM_CODE_RE.findall(combined)))

        return filing.model_copy(
            update={
                "primary_doc_url": primary_url or filing.filing_url,
                "document_snippet": combined,
                "item_codes": item_codes,
            }
        )
