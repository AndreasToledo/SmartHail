"""Application services shared by the mobile web app and IoT adapters."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from IA.front_risk import assess_risk
from IoT_int.adapters import AdapterConfigurationError, CoverAdapter, SensorAdapter
from IoT_int.sensor_simulator import SensorSimulator
from smarthail.config import Settings
from smarthail.contracts import validate_weather_record
from smarthail.event_store import EventStore, utc_now_iso
from smarthail.weather_api import WeatherProviderError, fetch_weather


class DashboardService:
    def __init__(
        self,
        settings: Settings,
        sensor: SensorAdapter,
        cover: CoverAdapter,
        event_store: EventStore,
        weather_fetcher: Callable[[Settings], list[dict[str, Any]]] = fetch_weather,
    ) -> None:
        self.settings = settings
        self.sensor = sensor
        self.cover = cover
        self.event_store = event_store
        self.weather_fetcher = weather_fetcher
        self.weather_records: list[dict[str, Any]] = []
        self.weather_updated_at: str | None = None
        self.weather_error: str | None = None

    def status(self) -> dict[str, Any]:
        sensor_record = self.sensor.read()
        validate_weather_record(sensor_record)
        assessment = assess_risk([sensor_record, *self.weather_records], self.settings)
        cover_status = self.cover.status()
        simulated_adapters = [
            self.sensor.is_simulated,
            self.cover.is_simulated,
        ]
        mode = (
            "simulation"
            if all(simulated_adapters)
            else "hardware"
            if not any(simulated_adapters)
            else "hybrid"
        )
        return {
            "generated_at": utc_now_iso(),
            "mode": mode,
            "sensor": {
                "adapter_id": self.sensor.adapter_id,
                "is_simulated": self.sensor.is_simulated,
                "record": sensor_record,
            },
            "risk": assessment,
            "cover": cover_status,
            "weather_api": {
                "provider": "open-meteo",
                "configured": (
                    self.settings.latitude is not None
                    and self.settings.longitude is not None
                ),
                "updated_at": self.weather_updated_at,
                "error": self.weather_error,
                "records": self.weather_records,
            },
            "capabilities": {
                "risk_modes": ["frost"],
                "sensor_adapter": self.sensor.adapter_id,
                "cover_adapter": self.cover.adapter_id,
            },
        }

    def set_simulation_scenario(self, scenario: str) -> dict[str, Any]:
        if not isinstance(self.sensor, SensorSimulator):
            raise AdapterConfigurationError(
                "Cenários só podem ser alterados quando o sensor simulado está ativo."
            )
        self.sensor.set_scenario(scenario)
        correlation_id = str(uuid.uuid4())
        self.event_store.append(
            correlation_id,
            "simulation_scenario_changed",
            {"scenario": scenario},
        )
        return self.status()

    def refresh_weather(self) -> dict[str, Any]:
        try:
            records = self.weather_fetcher(self.settings)
        except WeatherProviderError as error:
            self.weather_error = str(error)
            self.event_store.append(
                str(uuid.uuid4()),
                "weather_error",
                {"message": self.weather_error},
            )
            raise

        for record in records:
            validate_weather_record(record)
        self.weather_records = records
        self.weather_updated_at = utc_now_iso()
        self.weather_error = None
        correlation_id = str(uuid.uuid4())
        for record in records:
            self.event_store.append(correlation_id, "weather_data_received", record)
        return {
            "updated_at": self.weather_updated_at,
            "records": self.weather_records,
        }

    def send_cover_command(self, action: str, confirmed: bool) -> dict[str, Any]:
        if action not in {"deploy", "retract", "get_status"}:
            raise ValueError("Ação inválida. Use deploy, retract ou get_status.")
        if action in {"deploy", "retract"} and confirmed is not True:
            raise ValueError("Confirme explicitamente a ação antes de enviar o comando.")

        correlation_id = str(uuid.uuid4())
        if action == "get_status":
            result = self.cover.status()
            self.event_store.append(correlation_id, "cover_status_requested", result)
            return result

        issued_at = datetime.now(timezone.utc)
        command = {
            "command_id": str(uuid.uuid4()),
            "device_id": self.cover.device_id,
            "action": action,
            "issued_at": _iso_utc(issued_at),
            "expires_at": _iso_utc(issued_at + timedelta(minutes=1)),
            "requested_by": "user",
            "reason": "Comando manual enviado pelo aplicativo.",
        }
        self.event_store.append(correlation_id, "device_command", command)
        response = self.cover.execute(command)
        self.event_store.append(correlation_id, "device_response", response)
        return response


def _iso_utc(value: datetime) -> str:
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")
