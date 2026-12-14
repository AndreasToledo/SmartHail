"""Simulador de leituras no local do veículo"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from smarthail.contracts import validate_weather_record


SCENARIOS = ("low-risk", "frost-risk", "moderate-risk", "stale", "missing-humidity")
SENSOR_ID = "vehicle-sensor-01"


class SensorSimulator:
    adapter_id = "simulated-weather-sensor"
    is_simulated = True

    def __init__(
        self,
        scenario: str = "frost-risk",
        latitude: float = 0,
        longitude: float = 0,
    ) -> None:
        self.latitude = latitude
        self.longitude = longitude
        self.set_scenario(scenario)

    def set_scenario(self, scenario: str) -> None:
        if not isinstance(scenario, str) or scenario not in SCENARIOS:
            raise ValueError("Cenário de sensor desconhecido: " + str(scenario))
        self.scenario = scenario

    def read(self) -> dict[str, Any]:
        return simulate_sensor_reading(
            self.scenario,
            latitude=self.latitude,
            longitude=self.longitude,
        )


def simulate_sensor_reading(
    scenario: str,
    latitude: float = 0,
    longitude: float = 0,
    now: datetime | None = None,
) -> dict[str, Any]:
    if scenario not in SCENARIOS:
        raise ValueError("Cenário de sensor desconhecido: " + scenario)
    timestamp = now or datetime.now(timezone.utc)
    measures: dict[str, Any]
    if scenario == "low-risk":
        measures = {"temperature_c": 12.0, "relative_humidity_pct": 45.0}
    elif scenario == "moderate-risk":
        measures = {"temperature_c": 4.0, "relative_humidity_pct": 75.0}
    elif scenario == "missing-humidity":
        measures = {"temperature_c": 1.0}
    else:
        measures = {"temperature_c": 1.0, "relative_humidity_pct": 90.0}
    if scenario == "stale":
        timestamp -= timedelta(hours=1)

    record: dict[str, Any] = {
        "schema_version": "1.0",
        "record_id": str(uuid.uuid4()),
        "source": "sensor",
        "source_id": SENSOR_ID,
        "record_type": "observation",
        "recorded_at": _iso_utc(timestamp),
        "location": {"latitude": latitude, "longitude": longitude},
        "measures": measures,
    }
    validate_weather_record(record)
    return record


def _iso_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
