"""Registro de eventos append-only em JSON Lines para o MVP"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class EventStore:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)

    def append(self, correlation_id: str, event_type: str, payload: dict[str, Any]) -> None:
        event = {
            "event_id": str(uuid.uuid4()),
            "correlation_id": correlation_id,
            "event_type": event_type,
            "recorded_at": utc_now_iso(),
            "payload": payload,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as event_file:
            event_file.write(json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n")
