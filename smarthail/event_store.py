"""Registro de eventos append-only em JSON Lines para o MVP"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class EventStoreError(RuntimeError):
    """O arquivo de eventos não pode ser lido ou contém uma linha inválida."""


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

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        if not 1 <= limit <= 100:
            raise ValueError("limit deve estar entre 1 e 100.")
        if not self.path.exists():
            return []
        try:
            with self.path.open(encoding="utf-8") as event_file:
                lines = event_file.readlines()
        except OSError as error:
            raise EventStoreError("Não foi possível ler o registro de eventos.") from error

        events: list[dict[str, Any]] = []
        for line_number, line in enumerate(reversed(lines), start=1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as error:
                raise EventStoreError(
                    f"Linha JSON inválida no registro de eventos (posição reversa {line_number})."
                ) from error
            if isinstance(event, dict):
                events.append(event)
            if len(events) == limit:
                break
        return events
