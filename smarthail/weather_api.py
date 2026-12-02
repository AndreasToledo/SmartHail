"""Adaptador HTTP para a API Open-Meteo"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from typing import Any

from smarthail.config import Settings
from smarthail.contracts import ContractError, validate_weather_record


class WeatherProviderError(RuntimeError):
    """Falha explícita ao consultar ou interpretar o provedor meteorológico."""


def fetch_weather(settings: Settings) -> list[dict[str, Any]]:
    if settings.latitude is None or settings.longitude is None:
        raise WeatherProviderError("Configure latitude e longitude antes de consultar a API.")

    query = urllib.parse.urlencode(
        {
            "latitude": settings.latitude,
            "longitude": settings.longitude,
            "current": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m",
            "hourly": (
                "temperature_2m,relative_humidity_2m,precipitation_probability,"
                "precipitation,wind_speed_10m"
            ),
            "forecast_days": 1,
            "timezone": "UTC",
        }
    )
    request = urllib.request.Request(
        settings.weather_api_url + "?" + query,
        headers={"Accept": "application/json", "User-Agent": "SmartHail-MVP/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=settings.weather_timeout_seconds) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise WeatherProviderError("Falha na consulta Open-Meteo: " + str(error)) from error

    return _normalize_open_meteo(payload, settings)


def _normalize_open_meteo(
    payload: dict[str, Any], settings: Settings
) -> list[dict[str, Any]]:
    if settings.latitude is None or settings.longitude is None:
        raise WeatherProviderError("Localização não configurada.")
    try:
        current = payload["current"]
        current_time = _parse_provider_time(current["time"])
        location = {"latitude": settings.latitude, "longitude": settings.longitude}
        observation = _record(
            record_type="observation",
            recorded_at=current_time,
            location=location,
            measures={
                "temperature_c": current.get("temperature_2m"),
                "relative_humidity_pct": current.get("relative_humidity_2m"),
                "precipitation_mm_h": current.get("precipitation"),
                "wind_speed_m_s": current.get("wind_speed_10m"),
            },
        )
        records = [observation]
        hourly = payload["hourly"]
        hourly_times = hourly["time"]
        index = next(
            (i for i, value in enumerate(hourly_times) if _parse_provider_time(value) >= current_time),
            None,
        )
        if index is not None:
            valid_at = _parse_provider_time(hourly_times[index])
            forecast = _record(
                record_type="forecast",
                recorded_at=current_time,
                valid_at=valid_at,
                location=location,
                measures={
                    "temperature_c": _at(hourly, "temperature_2m", index),
                    "relative_humidity_pct": _at(hourly, "relative_humidity_2m", index),
                    "precipitation_probability_pct": _at(
                        hourly, "precipitation_probability", index
                    ),
                    "precipitation_mm_h": _at(hourly, "precipitation", index),
                    "wind_speed_m_s": _at(hourly, "wind_speed_10m", index),
                },
            )
            records.append(forecast)
        return records
    except (KeyError, IndexError, TypeError, ValueError, ContractError) as error:
        raise WeatherProviderError("Resposta Open-Meteo inválida: " + str(error)) from error


def _record(
    *,
    record_type: str,
    recorded_at: datetime,
    location: dict[str, float],
    measures: dict[str, Any],
    valid_at: datetime | None = None,
) -> dict[str, Any]:
    normalized_measures = {
        key: value for key, value in measures.items() if value is not None
    }
    record: dict[str, Any] = {
        "schema_version": "1.0",
        "record_id": str(uuid.uuid4()),
        "source": "weather_api",
        "source_id": "open-meteo",
        "record_type": record_type,
        "recorded_at": _iso_utc(recorded_at),
        "location": location,
        "measures": normalized_measures,
    }
    if valid_at is not None:
        record["valid_at"] = _iso_utc(valid_at)
    validate_weather_record(record)
    return record


def _at(hourly: dict[str, Any], key: str, index: int) -> Any:
    values = hourly.get(key)
    return values[index] if values is not None and index < len(values) else None


def _parse_provider_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _iso_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
