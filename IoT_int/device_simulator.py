"""Simulador idempotente do atuador da capa veicular"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


class DeviceSimulator:
    adapter_id = "simulated-cover-device"
    is_simulated = True

    def __init__(self, device_id: str, behavior: str = "success") -> None:
        if behavior not in {"success", "fail"}:
            raise ValueError("behavior deve ser success ou fail.")
        self.device_id = device_id
        self.behavior = behavior
        self.state = "retracted"
        self._responses: dict[str, dict[str, Any]] = {}

    def status(self) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "adapter_id": self.adapter_id,
            "is_simulated": self.is_simulated,
            "device_state": self.state,
            "reported_at": _utc_now(),
        }

    def execute(self, command: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
        command_id = command.get("command_id")
        if not isinstance(command_id, str) or not command_id:
            raise ValueError("Comando deve conter command_id.")
        if command_id in self._responses:
            return dict(self._responses[command_id])

        action = command.get("action")
        if command.get("device_id") != self.device_id:
            response = self._response(command_id, "rejected", "unknown", "wrong_device")
        elif action not in {"deploy", "retract", "get_status"}:
            response = self._response(command_id, "rejected", self.state, "unsupported_action")
        elif action != "get_status" and self._is_expired(command, now or datetime.now(timezone.utc)):
            response = self._response(command_id, "rejected", self.state, "command_expired")
        elif self.behavior == "fail" and action != "get_status":
            self.state = "fault"
            response = self._response(command_id, "failed", self.state, "simulated_actuator_failure")
        else:
            if action == "deploy":
                self.state = "deployed"
            elif action == "retract":
                self.state = "retracted"
            response = self._response(command_id, "completed", self.state)
        self._responses[command_id] = response
        return dict(response)

    def _is_expired(self, command: dict[str, Any], now: datetime) -> bool:
        expires_at = command.get("expires_at")
        if not isinstance(expires_at, str):
            return True
        try:
            expiry = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        except ValueError:
            return True
        if expiry.tzinfo is None:
            return True
        return now.astimezone(timezone.utc) >= expiry.astimezone(timezone.utc)

    def _response(
        self,
        command_id: str,
        status: str,
        device_state: str,
        error_code: str | None = None,
    ) -> dict[str, Any]:
        response: dict[str, Any] = {
            "command_id": command_id,
            "device_id": self.device_id,
            "reported_at": _utc_now(),
            "status": status,
            "device_state": device_state,
        }
        if error_code:
            response["error_code"] = error_code
        return response


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")