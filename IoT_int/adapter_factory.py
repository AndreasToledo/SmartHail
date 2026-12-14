"""Registry for replaceable sensor and cover adapters."""

from __future__ import annotations

from collections.abc import Callable

from IoT_int.adapters import (
    AdapterConfigurationError,
    CoverAdapter,
    SensorAdapter,
)
from IoT_int.device_simulator import DeviceSimulator
from IoT_int.sensor_simulator import SensorSimulator
from smarthail.config import Settings


SensorFactory = Callable[[Settings], SensorAdapter]
CoverFactory = Callable[[Settings], CoverAdapter]


def _simulated_sensor(settings: Settings) -> SensorAdapter:
    return SensorSimulator(
        latitude=settings.latitude or 0,
        longitude=settings.longitude or 0,
    )


def _simulated_cover(settings: Settings) -> CoverAdapter:
    return DeviceSimulator(settings.device_id)


_SENSOR_FACTORIES: dict[str, SensorFactory] = {"simulator": _simulated_sensor}
_COVER_FACTORIES: dict[str, CoverFactory] = {"simulator": _simulated_cover}


def register_sensor_adapter(name: str, factory: SensorFactory) -> None:
    if not name or name in _SENSOR_FACTORIES:
        raise ValueError("Nome de adaptador de sensor vazio ou já registrado.")
    _SENSOR_FACTORIES[name] = factory


def register_cover_adapter(name: str, factory: CoverFactory) -> None:
    if not name or name in _COVER_FACTORIES:
        raise ValueError("Nome de adaptador de capa vazio ou já registrado.")
    _COVER_FACTORIES[name] = factory


def create_sensor_adapter(name: str, settings: Settings) -> SensorAdapter:
    factory = _SENSOR_FACTORIES.get(name)
    if factory is None:
        raise AdapterConfigurationError(
            f"Adaptador de sensor '{name}' não está registrado."
        )
    return factory(settings)


def create_cover_adapter(name: str, settings: Settings) -> CoverAdapter:
    factory = _COVER_FACTORIES.get(name)
    if factory is None:
        raise AdapterConfigurationError(
            f"Adaptador de capa '{name}' não está registrado."
        )
    return factory(settings)
