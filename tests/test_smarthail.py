from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from IA.front_risk import assess_risk
from IoT_int.device_simulator import DeviceSimulator
from IoT_int.sensor_simulator import simulate_sensor_reading
from smarthail.config import DEFAULT_CONFIG_PATH, load_settings
from smarthail.contracts import ContractError, validate_weather_record
from smarthail.pipeline import run_demo
from smarthail.weather_api import WeatherProviderError, _normalize_open_meteo


class WeatherContractTests(unittest.TestCase):
    def test_sensor_scenario_is_a_valid_normalized_record(self) -> None:
        record = simulate_sensor_reading("frost-risk")
        validate_weather_record(record)
        self.assertEqual(record["source"], "sensor")
        self.assertEqual(record["record_type"], "observation")

    def test_forecast_requires_valid_at(self) -> None:
        record = simulate_sensor_reading("low-risk")
        record["record_type"] = "forecast"
        with self.assertRaises(ContractError):
            validate_weather_record(record)

    def test_open_meteo_response_normalizes_observation_and_forecast(self) -> None:
        settings = load_settings(DEFAULT_CONFIG_PATH)
        settings = settings.__class__(**{**settings.__dict__, "latitude": 45.0, "longitude": 9.0})
        payload = {
            "current": {
                "time": "2026-11-25T10:00",
                "temperature_2m": 1.2,
                "relative_humidity_2m": 88,
                "precipitation": 0.0,
                "wind_speed_10m": 2.0,
            },
            "hourly": {
                "time": ["2026-11-25T10:00", "2026-11-25T11:00"],
                "temperature_2m": [1.2, 0.8],
                "relative_humidity_2m": [88, 90],
                "precipitation_probability": [0, 5],
                "precipitation": [0, 0],
                "wind_speed_10m": [2, 3],
            },
        }
        records = _normalize_open_meteo(payload, settings)
        self.assertEqual([record["record_type"] for record in records], ["observation", "forecast"])
        self.assertEqual(records[1]["measures"]["temperature_c"], 1.2)
        self.assertIn("valid_at", records[1])

    def test_invalid_provider_payload_is_explicit(self) -> None:
        settings = load_settings(DEFAULT_CONFIG_PATH)
        settings = settings.__class__(**{**settings.__dict__, "latitude": 45.0, "longitude": 9.0})
        with self.assertRaises(WeatherProviderError):
            _normalize_open_meteo({}, settings)


class RiskTests(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = load_settings(DEFAULT_CONFIG_PATH)
        self.now = datetime.now(timezone.utc)

    def test_high_local_risk_is_detected(self) -> None:
        record = simulate_sensor_reading("frost-risk", now=self.now)
        assessment = assess_risk([record], self.settings, self.now)
        self.assertEqual(assessment["risk_level"], "high")
        self.assertIn(record["record_id"], assessment["evidence_record_ids"])

    def test_stale_local_data_is_unknown(self) -> None:
        record = simulate_sensor_reading("stale", now=self.now)
        assessment = assess_risk([record], self.settings, self.now)
        self.assertEqual(assessment["risk_level"], "unknown")

    def test_missing_humidity_blocks_assessment(self) -> None:
        record = simulate_sensor_reading("missing-humidity", now=self.now)
        assessment = assess_risk([record], self.settings, self.now)
        self.assertEqual(assessment["risk_level"], "unknown")

    def test_weather_forecast_alone_cannot_trigger_risk(self) -> None:
        forecast = simulate_sensor_reading("frost-risk", now=self.now)
        forecast["source"] = "weather_api"
        forecast["source_id"] = "test-provider"
        forecast["record_type"] = "forecast"
        forecast["valid_at"] = forecast["recorded_at"]
        assessment = assess_risk([forecast], self.settings, self.now)
        self.assertEqual(assessment["risk_level"], "unknown")


class DeviceSimulatorTests(unittest.TestCase):
    def _command(self, command_id: str = "cmd-1") -> dict[str, str]:
        now = datetime.now(timezone.utc)
        return {
            "command_id": command_id,
            "device_id": "cover-1",
            "action": "deploy",
            "issued_at": now.isoformat(),
            "expires_at": (now + timedelta(minutes=1)).isoformat(),
        }

    def test_deploy_confirms_completed_state_and_is_idempotent(self) -> None:
        device = DeviceSimulator("cover-1")
        command = self._command()
        first = device.execute(command)
        second = device.execute(command)
        self.assertEqual(first["status"], "completed")
        self.assertEqual(first["device_state"], "deployed")
        self.assertEqual(first, second)

    def test_expired_command_is_rejected(self) -> None:
        device = DeviceSimulator("cover-1")
        command = self._command()
        response = device.execute(command, now=datetime.now(timezone.utc) + timedelta(minutes=2))
        self.assertEqual(response["status"], "rejected")
        self.assertEqual(response["error_code"], "command_expired")


class PipelineTests(unittest.TestCase):
    def test_frost_risk_deploys_and_records_correlated_events(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "events.jsonl"
            result = run_demo(log_path=log_path)
            self.assertEqual(result["assessment"]["risk_level"], "high")
            self.assertEqual(result["device_response"]["device_state"], "deployed")
            events = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
            self.assertGreater(len(events), 4)
            self.assertTrue(all(event["correlation_id"] == result["correlation_id"] for event in events))

    def test_low_risk_does_not_send_deploy_command(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = run_demo(scenario="low-risk", log_path=Path(directory) / "events.jsonl")
            self.assertEqual(result["decision"]["action"], "no_action")
            self.assertIsNone(result["device_response"])

    def test_device_failure_is_not_reported_as_success(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = run_demo(
                device_behavior="fail",
                log_path=Path(directory) / "events.jsonl",
            )
            self.assertEqual(result["device_response"]["status"], "failed")
            self.assertEqual(result["device_response"]["device_state"], "fault")


if __name__ == "__main__":
    unittest.main()
