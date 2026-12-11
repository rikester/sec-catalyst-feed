"""Persistent deduplication store in work/state.json."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class DeduplicationState:
    """Tracks processed SEC accession numbers to prevent duplicate scoring/alerts."""

    def __init__(self, state_file: Path) -> None:
        self.state_file = state_file
        self._data: dict[str, Any] = {
            "updated_at_utc": None,
            "seen": {},
        }
        self._load()

    def _load(self) -> None:
        if not self.state_file.is_file():
            return
        try:
            raw = json.loads(self.state_file.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("seen"), dict):
                self._data = raw
        except (OSError, json.JSONDecodeError):
            # Start clean if state file was manually corrupted
            self._data = {"updated_at_utc": None, "seen": {}}

    def is_seen(self, accession_number: str) -> bool:
        return accession_number in self._data["seen"]

    def mark_seen(
        self,
        accession_number: str,
        *,
        form_type: str,
        company_name: str,
        materiality_score: int,
        sentiment: str,
        alert_triggered: bool,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self._data["updated_at_utc"] = now
        self._data["seen"][accession_number] = {
            "processed_at_utc": now,
            "form_type": form_type,
            "company_name": company_name,
            "materiality_score": materiality_score,
            "sentiment": sentiment,
            "alert_triggered": alert_triggered,
        }

    def save(self) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        # Keep the state file compact (latest 5,000 accession numbers)
        seen: dict[str, Any] = self._data["seen"]
        if len(seen) > 5000:
            items = list(seen.items())[-5000:]
            self._data["seen"] = dict(items)

        tmp_path = self.state_file.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps(self._data, indent=2, sort_keys=False),
            encoding="utf-8",
        )
        tmp_path.replace(self.state_file)

    @property
    def total_seen(self) -> int:
        return len(self._data["seen"])
