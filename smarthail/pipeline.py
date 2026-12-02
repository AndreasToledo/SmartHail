"""Orquestração do fluxo de demonstração e registro correlacionado"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from IA.front_risk import assess_risk
from IoT_int.device_simulator import DeviceSimulator
from IoT_int.sensor_simulator import simulate_sensor_reading
from smarthail.config import DEFAULT_CONFIG_PATH, PROJECT_ROOT, Settings, load_settings
from smarthail.event_store import EventStore
from smarthail.weather_api import WeatherProviderError, fetch_weather


DEFAULT_LOG_PATH = PROJECT_ROOT / "data" / "events.jsonl"


def run_demo(
    scenario: str = "frost-risk",
    include_weather: bool = False,
    device_behavior: str = "success",
    config_path: Path | str = DEFAULT_CONFIG_PATH,
    log_path: Path | str = DEFAULT_LOG_PATH,
) -> dict[str, Any]:
    settings = load_settings(config_path)
    correlation_id = str(uuid.uuid4())
    store = EventStore(log_path)
    store.append(
        correlation_id,
        "run_started",
        {"scenario": scenario, "weather_requested": include_weather},
    )

    sensor_record = simulate_sensor_reading(
        scenario,
        latitude=settings.latitude or 0,
        longitude=settings.longitude or 0,
    )
    records = [sensor_record]
    store.append(correlation_id, "data_received", sensor_record)
    weather_error = None
    if include_weather:
        try:
            weather_records = fetch_weather(settings)
        except WeatherProviderError as error:
            weather_error = str(error)
            store.append(correlation_id, "weather_error", {"message": weather_error})
        else:
            records.extend(weather_records)
            for record in weather_records:
                store.append(correlation_id, "data_received", record)

    assessment = assess_risk(records, settings)
    store.append(correlation_id, "risk_assessed", assessment)
    decision = _decide(assessment)
    store.append(correlation_id, "decision_made", decision)

    device_response = None
    if decision["action"] == "deploy":
        command = _make_command(settings, assessment, decision)
        store.append(correlation_id, "device_command", command)
        device_response = DeviceSimulator(
            settings.device_id, behavior=device_behavior
        ).execute(command)
        store.append(correlation_id, "device_response", device_response)

    result = {
        "correlation_id": correlation_id,
        "sensor_record": sensor_record,
        "weather_records": records[1:],
        "weather_error": weather_error,
        "assessment": assessment,
        "decision": decision,
        "device_response": device_response,
        "event_log": str(Path(log_path)),
    }
    store.append(correlation_id, "run_completed", result)
    return result


def _decide(assessment: dict[str, Any]) -> dict[str, str]:
    if assessment["risk_level"] == "high":
        return {
            "action": "deploy",
            "reason": "Risco alto confirmado por uma leitura local recente do veículo.",
        }
    if assessment["risk_level"] == "unknown":
        return {
            "action": "no_action",
            "reason": "Dados locais indisponíveis ou insuficientes; ativação automática bloqueada.",
        }
    return {
        "action": "no_action",
        "reason": "O risco local não atingiu o nível configurado para ativação automática.",
    }


def _make_command(
    settings: Settings,
    assessment: dict[str, Any],
    decision: dict[str, str],
) -> dict[str, Any]:
    issued_at = datetime.now(timezone.utc)
    return {
        "command_id": str(uuid.uuid4()),
        "device_id": settings.device_id,
        "action": decision["action"],
        "issued_at": _iso_utc(issued_at),
        "expires_at": _iso_utc(issued_at + timedelta(minutes=5)),
        "requested_by": "system",
        "reason": decision["reason"],
        "assessment_id": assessment["assessment_id"],
    }


def _iso_utc(value: datetime) -> str:
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")
