from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from IoT_int.adapter_factory import create_sensor_adapter
from IoT_int.adapters import AdapterConfigurationError
from IoT_int.device_simulator import DeviceSimulator
from IoT_int.sensor_simulator import SensorSimulator
from smarthail.config import DEFAULT_CONFIG_PATH, load_settings
from smarthail.dashboard_service import DashboardService
from smarthail.event_store import EventStore
from app_server import create_server


class DashboardServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        settings = load_settings(DEFAULT_CONFIG_PATH)
        self.sensor = SensorSimulator(scenario="frost-risk")
        self.cover = DeviceSimulator(settings.device_id)
        self.store = EventStore(Path(self.temp_dir.name) / "events.jsonl")
        self.service = DashboardService(settings, self.sensor, self.cover, self.store)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_status_uses_injected_adapters_and_marks_simulation(self) -> None:
        status = self.service.status()
        self.assertEqual(status["mode"], "simulation")
        self.assertEqual(status["risk"]["risk_level"], "high")
        self.assertTrue(status["sensor"]["is_simulated"])
        self.assertEqual(status["cover"]["device_state"], "retracted")

    def test_manual_cover_action_requires_confirmation_and_records_response(self) -> None:
        with self.assertRaises(ValueError):
            self.service.send_cover_command("deploy", confirmed=False)
        response = self.service.send_cover_command("deploy", confirmed=True)
        self.assertEqual(response["status"], "completed")
        self.assertEqual(response["device_state"], "deployed")
        events = self.store.recent()
        self.assertEqual(
            [event["event_type"] for event in events],
            ["device_response", "device_command"],
        )

    def test_simulation_scenario_change_is_recorded(self) -> None:
        status = self.service.set_simulation_scenario("low-risk")
        self.assertEqual(status["risk"]["risk_level"], "low")
        self.assertEqual(self.store.recent()[0]["event_type"], "simulation_scenario_changed")

    def test_unregistered_hardware_adapter_fails_instead_of_falling_back(self) -> None:
        settings = load_settings(DEFAULT_CONFIG_PATH)
        with self.assertRaises(AdapterConfigurationError):
            create_sensor_adapter("pic32-bz6", settings)


class DashboardHttpTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        settings = load_settings(DEFAULT_CONFIG_PATH)
        service = DashboardService(
            settings,
            SensorSimulator(),
            DeviceSimulator(settings.device_id),
            EventStore(Path(self.temp_dir.name) / "events.jsonl"),
        )
        self.server = create_server("127.0.0.1", 0, service=service)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temp_dir.cleanup()

    def test_dashboard_and_api_are_served_from_same_origin(self) -> None:
        with urlopen(self.base_url + "/api/v1/status") as response:
            status = json.loads(response.read())
        self.assertEqual(status["mode"], "simulation")
        self.assertEqual(status["risk"]["risk_level"], "high")
        with urlopen(self.base_url + "/") as response:
            self.assertIn(b"SmartHail", response.read())

    def test_unconfirmed_action_is_rejected_by_http_api(self) -> None:
        request = Request(
            self.base_url + "/api/v1/device/commands",
            data=json.dumps({"action": "deploy", "confirmed": False}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            urlopen(request)
        except HTTPError as error:
            try:
                self.assertEqual(error.code, 400)
            finally:
                error.close()
        else:
            self.fail("A API deveria rejeitar comando não confirmado.")
