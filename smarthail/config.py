"""Carregamento de configuração local e overrides de ambiente"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "API_confs" / "settings.json"


class ConfigurationError(ValueError):
    """Configuração ausente ou inválida."""


@dataclass(frozen=True)
class Settings:
    latitude: float | None
    longitude: float | None
    weather_api_url: str
    weather_timeout_seconds: float
    sensor_max_age_seconds: int
    frost_temperature_c: float
    frost_humidity_pct: float
    moderate_temperature_c: float
    moderate_humidity_pct: float
    device_id: str
    sensor_adapter: str
    cover_adapter: str


def load_settings(path: Path | str = DEFAULT_CONFIG_PATH) -> Settings:
    config_path = Path(path)
    try:
        with config_path.open(encoding="utf-8") as config_file:
            raw: dict[str, Any] = json.load(config_file)
    except OSError as error:
        raise ConfigurationError("Não foi possível ler " + str(config_path)) from error
    except json.JSONDecodeError as error:
        raise ConfigurationError("JSON de configuração inválido: " + str(config_path)) from error

    api = raw.get("weather_api", {})
    location = raw.get("location", {})
    risk = raw.get("risk_rules", {})
    device = raw.get("device", {})
    iot = raw.get("iot", {})
    latitude = _optional_number(
        os.environ.get("SMARTHAIL_LATITUDE", location.get("latitude")),
        "latitude",
        -90,
        90,
    )
    longitude = _optional_number(
        os.environ.get("SMARTHAIL_LONGITUDE", location.get("longitude")),
        "longitude",
        -180,
        180,
    )
    if (latitude is None) != (longitude is None):
        raise ConfigurationError("Configure latitude e longitude juntas.")

    settings = Settings(
        latitude=latitude,
        longitude=longitude,
        weather_api_url=os.environ.get(
            "SMARTHAIL_WEATHER_API_URL",
            api.get("url", "https://api.open-meteo.com/v1/forecast"),
        ),
        weather_timeout_seconds=_positive_number(
            os.environ.get("SMARTHAIL_WEATHER_TIMEOUT_SECONDS", api.get("timeout_seconds", 10)),
            "weather_timeout_seconds",
        ),
        sensor_max_age_seconds=_positive_integer(
            os.environ.get("SMARTHAIL_SENSOR_MAX_AGE_SECONDS", raw.get("sensor_max_age_seconds", 900)),
            "sensor_max_age_seconds",
        ),
        frost_temperature_c=_number(risk.get("frost_temperature_c", 2), "frost_temperature_c"),
        frost_humidity_pct=_bounded_number(
            risk.get("frost_humidity_pct", 80), "frost_humidity_pct", 0, 100
        ),
        moderate_temperature_c=_number(
            risk.get("moderate_temperature_c", 5), "moderate_temperature_c"
        ),
        moderate_humidity_pct=_bounded_number(
            risk.get("moderate_humidity_pct", 70), "moderate_humidity_pct", 0, 100
        ),
        device_id=str(device.get("device_id", "vehicle-cover-01")),
        sensor_adapter=_required_string(iot.get("sensor_adapter", "simulator"), "sensor_adapter"),
        cover_adapter=_required_string(iot.get("cover_adapter", "simulator"), "cover_adapter"),
    )
    if not settings.weather_api_url.startswith("https://"):
        raise ConfigurationError("weather_api.url deve usar HTTPS.")
    if not settings.device_id:
        raise ConfigurationError("device.device_id não pode ser vazio.")
    if settings.frost_temperature_c >= settings.moderate_temperature_c:
        raise ConfigurationError("O limite de geada deve ser menor que o limite moderado.")
    if settings.frost_humidity_pct < settings.moderate_humidity_pct:
        raise ConfigurationError("O limite de umidade para geada deve ser maior ou igual ao moderado.")
    return settings


def _optional_number(value: Any, name: str, minimum: float, maximum: float) -> float | None:
    if value is None or value == "":
        return None
    number = _number(value, name)
    if not minimum <= number <= maximum:
        raise ConfigurationError(name + " fora do intervalo permitido.")
    return number


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool):
        raise ConfigurationError(name + " deve ser numérico.")
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise ConfigurationError(name + " deve ser numérico.") from error
    if number != number or number in (float("inf"), float("-inf")):
        raise ConfigurationError(name + " deve ser finito.")
    return number


def _positive_number(value: Any, name: str) -> float:
    number = _number(value, name)
    if number <= 0:
        raise ConfigurationError(name + " deve ser maior que zero.")
    return number


def _positive_integer(value: Any, name: str) -> int:
    number = _number(value, name)
    if not number.is_integer() or number <= 0:
        raise ConfigurationError(name + " deve ser um inteiro positivo.")
    return int(number)


def _bounded_number(value: Any, name: str, minimum: float, maximum: float) -> float:
    number = _number(value, name)
    if not minimum <= number <= maximum:
        raise ConfigurationError(name + " fora do intervalo permitido.")
    return number


def _required_string(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(name + " deve ser uma string não vazia.")
    return value.strip()
