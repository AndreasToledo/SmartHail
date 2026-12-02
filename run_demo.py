"""Executa uma demonstração ponta a ponta do SmartHail."""

from __future__ import annotations

import argparse
import json

from IoT_int.sensor_simulator import SCENARIOS
from smarthail.config import DEFAULT_CONFIG_PATH
from smarthail.pipeline import DEFAULT_LOG_PATH, run_demo


def main() -> None:
    parser = argparse.ArgumentParser(description="Simula o fluxo ponta a ponta do SmartHail.")
    parser.add_argument("--scenario", choices=SCENARIOS, default="frost-risk")
    parser.add_argument(
        "--weather",
        action="store_true",
        help="Consulta a API Open-Meteo; requer latitude/longitude em settings.json.",
    )
    parser.add_argument(
        "--device-behavior",
        choices=("success", "fail"),
        default="success",
        help="Controla a resposta simulada do atuador.",
    )
    parser.add_argument("--config", help="Caminho alternativo para settings.json.")
    parser.add_argument("--log", help="Caminho alternativo para o registro JSONL.")
    args = parser.parse_args()
    result = run_demo(
        scenario=args.scenario,
        include_weather=args.weather,
        device_behavior=args.device_behavior,
        config_path=args.config or DEFAULT_CONFIG_PATH,
        log_path=args.log or DEFAULT_LOG_PATH,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
