"""Baseline explicável para estimativa de risco de geada."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from smarthail.config import Settings
from smarthail.contracts import ContractError, parse_timestamp, validate_weather_record


METHOD_VERSION = "rules-v1"


def assess_risk(
    records: list[dict[str, Any]],
    settings: Settings,
    evaluated_at: datetime | None = None,
) -> dict[str, Any]:
    """Avalia risco usando o sensor local; a previsão é evidência contextual."""
    now = evaluated_at or datetime.now(timezone.utc)
    sensor_records = [
        record
        for record in records
        if record.get("source") == "sensor" and record.get("record_type") == "observation"
    ]
    try:
        for record in records:
            validate_weather_record(record)
    except (ContractError, KeyError) as error:
        return _unknown(str(error), [], now)

    if not sensor_records:
        return _unknown("Não há observação local do sensor do veículo.", [], now)

    sensor = max(sensor_records, key=lambda item: parse_timestamp(item["recorded_at"]))
    evidence_ids = [sensor["record_id"]]
    sensor_time = parse_timestamp(sensor["recorded_at"])
    age_seconds = (now - sensor_time).total_seconds()
    if age_seconds < -60:
        return _unknown("A leitura do sensor está no futuro.", evidence_ids, now)
    if age_seconds > settings.sensor_max_age_seconds:
        return _unknown("A leitura local do sensor está desatualizada.", evidence_ids, now)

    measures = sensor["measures"]
    temperature = measures.get("temperature_c")
    humidity = measures.get("relative_humidity_pct")
    if temperature is None or humidity is None:
        return _unknown(
            "A leitura local precisa de temperatura e umidade para avaliar geada.",
            evidence_ids,
            now,
        )

    forecast_notes, forecast_ids = _forecast_context(records, settings)
    evidence_ids.extend(forecast_ids)
    if (
        temperature <= settings.frost_temperature_c
        and humidity >= settings.frost_humidity_pct
    ):
        level = "high"
        score = 0.9
        explanation = (
            f"Sensor local: {temperature:.1f} °C e umidade relativa de {humidity:.0f}%; "
            "ambos cruzam os limites configurados para risco alto."
        )
    elif (
        temperature <= settings.moderate_temperature_c
        and humidity >= settings.moderate_humidity_pct
    ):
        level = "moderate"
        score = 0.55
        explanation = (
            f"Sensor local: {temperature:.1f} °C e umidade relativa de {humidity:.0f}%; "
            "condições dentro da faixa moderada configurada."
        )
    else:
        level = "low"
        score = 0.1
        explanation = (
            f"Sensor local: {temperature:.1f} °C e umidade relativa de {humidity:.0f}%; "
            "os limites de risco configurados não foram atingidos."
        )
    if forecast_notes:
        explanation += " Contexto de previsão: " + "; ".join(forecast_notes)
    return {
        "assessment_id": str(uuid.uuid4()),
        "evaluated_at": _iso_utc(now),
        "risk_level": level,
        "risk_score": score,
        "evidence_record_ids": evidence_ids,
        "method_version": METHOD_VERSION,
        "explanation": explanation,
    }


def _forecast_context(
    records: list[dict[str, Any]], settings: Settings
) -> tuple[list[str], list[str]]:
    notes: list[str] = []
    evidence_ids: list[str] = []
    for record in records:
        if record.get("source") != "weather_api" or record.get("record_type") != "forecast":
            continue
        measures = record["measures"]
        temperature = measures.get("temperature_c")
        humidity = measures.get("relative_humidity_pct")
        if (
            temperature is not None
            and humidity is not None
            and temperature <= settings.frost_temperature_c
            and humidity >= settings.frost_humidity_pct
        ):
            notes.append("a previsão também cruza os limites de risco alto")
            evidence_ids.append(record["record_id"])
    return notes, evidence_ids


def _unknown(reason: str, evidence_ids: list[str], now: datetime) -> dict[str, Any]:
    return {
        "assessment_id": str(uuid.uuid4()),
        "evaluated_at": _iso_utc(now),
        "risk_level": "unknown",
        "evidence_record_ids": evidence_ids,
        "method_version": METHOD_VERSION,
        "explanation": reason,
    }


def _iso_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")