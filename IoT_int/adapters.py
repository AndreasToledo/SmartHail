"""Interfaces for sensor and cover adapters."""

from __future__ import annotations

from typing import Any, Protocol


class AdapterConfigurationError(RuntimeError):
    """Um adaptador solicitado não foi registrado ou não está disponível."""


class SensorAdapter(Protocol):
    adapter_id: str
    is_simulated: bool

    def read(self) -> dict[str, Any]:
        """Return one normalized sensor observation."""


class CoverAdapter(Protocol):
    adapter_id: str
    device_id: str
    is_simulated: bool

    def execute(self, command: dict[str, Any]) -> dict[str, Any]:
        """Execute a normalized cover command and return its acknowledgement."""

    def status(self) -> dict[str, Any]:
        """Return the most recently confirmed cover state."""
