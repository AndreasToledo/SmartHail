"""Validação mínima dos registros meteorológicos compartilhados entre componentes"""

from __future__ import annotations

from datetime import datetime
from math import isfinite
from typing import Any


_MEASURE_RANGES = {
    "relative_humidity_pct": (0, 100),
    "precipitation_probability_pct": (0, 100),
    "precipitation_mm_h": (0, None),
    "wind_speed_m_s": (0, None),
}
_ALLOWED_MEASURES = {
    "temperature_c",
    "relative_humidity_pct",
    "precipitation_probability_pct",
    "precipitation_mm_h",
    "wind_speed_m_s",
    "condition",
}


class ContractError(ValueError):
    """Um registro não respeita o contrato interno de dados meteorológicos."""


def parse_timestamp(value: str) -> datetime:
    """Interpreta um timestamp ISO 8601 com fuso horário."""
    if not isinstance(value, str):
        raise ContractError("Timestamp deve ser uma string ISO 8601.")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as error:
        raise ContractError("Timestamp ISO 8601 inválido.") from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ContractError("Timestamp deve conter fuso horário.")
    return parsed


def validate_weather_record(record: dict[str, Any]) -> None:
    """Valida os campos que os componentes do MVP usam do esquema JSON."""
    required = {
        "schema_version",
        "record_id",
        "source",
        "source_id",
        "record_type",
        "recorded_at",
        "location",
        "measures",
    }
    missing = required.difference(record)
    if missing:
        raise ContractError("Campos obrigatórios ausentes: " + ", ".join(sorted(missing)))
    if record["schema_version"] != "1.0":
        raise ContractError("schema_version não suportado.")
    if not isinstance(record["record_id"], str) or not record["record_id"]:
        raise ContractError("record_id deve ser uma string não vazia.")
    if record["source"] not in {"sensor", "weather_api"}:
        raise ContractError("source deve ser sensor ou weather_api.")
    if record["record_type"] not in {"observation", "forecast"}:
        raise ContractError("record_type deve ser observation ou forecast.")
    if not isinstance(record["source_id"], str) or not record["source_id"]:
        raise ContractError("source_id deve ser uma string não vazia.")
    parse_timestamp(record["recorded_at"])
    if record["record_type"] == "forecast":
        if "valid_at" not in record:
            raise ContractError("Previsões devem informar valid_at.")
        parse_timestamp(record["valid_at"])

    location = record["location"]
    if not isinstance(location, dict) or not {"latitude", "longitude"} <= location.keys():
        raise ContractError("location deve conter latitude e longitude.")
    _validate_number(location["latitude"], "latitude", -90, 90)
    _validate_number(location["longitude"], "longitude", -180, 180)

    measures = record["measures"]
    if not isinstance(measures, dict) or not measures:
        raise ContractError("measures deve conter ao menos uma medida.")
    if set(measures).difference(_ALLOWED_MEASURES):
        raise ContractError("measures contém campos não reconhecidos.")
    for key, value in measures.items():
        if key == "condition":
            if not isinstance(value, str) or not value:
                raise ContractError("condition deve ser uma string não vazia.")
            continue
        _validate_number(value, key)
        if key in _MEASURE_RANGES:
            minimum, maximum = _MEASURE_RANGES[key]
            _validate_number(value, key, minimum, maximum)


def _validate_number(
    value: Any,
    name: str,
    minimum: float | None = None,
    maximum: float | None = None,
) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContractError(name + " deve ser numérico.")
    if not isfinite(value):
        raise ContractError(name + " deve ser finito.")
    if minimum is not None and value < minimum:
        raise ContractError(name + " está abaixo do mínimo permitido.")
    if maximum is not None and value > maximum:
        raise ContractError(name + " está acima do máximo permitido.")
