"""Support for Elli Charger binary sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import override

from elli_client.models import ChargingSession
from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ElliBaseEntity, ElliConfigEntry, ElliDataUpdateCoordinator

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class ElliBinarySensorEntityDescription(BinarySensorEntityDescription):
    """Describe a binary sensor of one wallbox.

    value_fn receives the station's latest session, or None without one.
    """

    value_fn: Callable[[ChargingSession | None], bool]


def _is_charging(session: ChargingSession | None) -> bool:
    """Return True if the station is actively charging."""
    if not session:
        return False
    if session.charging_state and "charging" in session.charging_state.lower():
        return True
    return bool(
        session.momentary_charging_speed_watts
        and session.momentary_charging_speed_watts > 0
    )


def _has_active_session(session: ChargingSession | None) -> bool:
    """Return True if a car is connected: charging, or idle in an active session.

    The client passes the state on as the API sent it and the API documentation
    spells it in upper case, so the case is not relied on.
    """
    return bool(
        session
        and session.lifecycle_state
        and session.lifecycle_state.lower() == "active"
    )


BINARY_SENSORS: tuple[ElliBinarySensorEntityDescription, ...] = (
    ElliBinarySensorEntityDescription(
        key="charging",
        translation_key="charging",
        device_class=BinarySensorDeviceClass.BATTERY_CHARGING,
        value_fn=_is_charging,
    ),
    ElliBinarySensorEntityDescription(
        key="connected",
        translation_key="connected",
        device_class=BinarySensorDeviceClass.PLUG,
        value_fn=_has_active_session,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ElliConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Elli Charger binary sensors based on a config entry."""
    coordinator = entry.runtime_data
    known_stations: set[str] = set()

    @callback
    def add_new_entities() -> None:
        """Add the binary sensors of stations this poll reported first."""
        new_stations = [
            station.id
            for station in coordinator.data.stations
            if station.id not in known_stations
        ]
        if not new_stations:
            return
        known_stations.update(new_stations)
        async_add_entities(
            ElliBinarySensor(coordinator, station_id, description)
            for station_id in new_stations
            for description in BINARY_SENSORS
        )

    add_new_entities()
    entry.async_on_unload(coordinator.async_add_listener(add_new_entities))


class ElliBinarySensor(ElliBaseEntity, BinarySensorEntity):
    """A binary sensor of one wallbox, defined by its entity description."""

    entity_description: ElliBinarySensorEntityDescription

    def __init__(
        self,
        coordinator: ElliDataUpdateCoordinator,
        station_id: str,
        description: ElliBinarySensorEntityDescription,
    ) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, station_id)
        self.entity_description = description
        self._attr_unique_id = f"{station_id}_{description.key}"

    @override
    @property
    def is_on(self) -> bool:
        """Return the state of the binary sensor."""
        return self.entity_description.value_fn(self._get_latest_session())
