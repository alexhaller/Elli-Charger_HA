"""Support for Elli Charger sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, override

from elli_client.models import ChargingSession, RFIDCard, Station
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfEnergy, UnitOfPower
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import ElliBaseEntity, ElliConfigEntry, ElliDataUpdateCoordinator
from .const import DOMAIN

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class ElliSensorEntityDescription(SensorEntityDescription):
    """Describe a sensor of one wallbox.

    value_fn receives the station and its latest session; either is None when
    the API no longer reports it. attrs_fn is set only for sensors that carry
    extra state attributes.
    """

    value_fn: Callable[[Station | None, ChargingSession | None], StateType | datetime]
    attrs_fn: Callable[[ChargingSession | None], dict[str, Any]] | None = None


def _last_session_state(
    station: Station | None, session: ChargingSession | None
) -> str | None:
    """Return the charging state of the latest session.

    "idle" without a session; None when a session reports neither state.
    """
    if not session:
        return "idle"
    return session.charging_state or session.lifecycle_state or None


def _last_session_attributes(session: ChargingSession | None) -> dict[str, Any]:
    """Return the details of the latest session."""
    if not session:
        return {}

    attrs: dict[str, Any] = {
        "session_id": session.id,
        "station_id": session.station_id,
    }

    if session.energy_consumption_wh is not None:
        attrs["session_energy"] = round(session.energy_consumption_wh / 1000, 2)
    if session.momentary_charging_speed_watts is not None:
        attrs["session_power"] = round(session.momentary_charging_speed_watts / 1000, 3)

    if session.lifecycle_state:
        attrs["lifecycle_state"] = session.lifecycle_state
    if session.charging_state:
        attrs["charging_state"] = session.charging_state

    if session.authentication_method:
        attrs["authentication_method"] = session.authentication_method
    if session.rfid_card_id:
        attrs["rfid_card_id"] = session.rfid_card_id
    if session.rfid_card_serial_number:
        attrs["rfid_card"] = session.rfid_card_serial_number
    if session.connector_id:
        attrs["connector_id"] = session.connector_id

    if session.start_date_time:
        attrs["start_time"] = session.start_date_time
    if session.end_date_time:
        attrs["end_time"] = session.end_date_time
    if session.last_updated:
        attrs["last_updated"] = session.last_updated

    return attrs


def _session_energy(
    station: Station | None, session: ChargingSession | None
) -> float | None:
    """Return the energy of the latest session in kWh.

    None, not 0, without a value: the sensor is TOTAL_INCREASING, so a 0 from
    a momentarily empty session list would count as a meter reset and the
    session's energy would be added to the statistics a second time.
    """
    if session and session.energy_consumption_wh is not None:
        return round(session.energy_consumption_wh / 1000, 2)
    return None


def _session_power(station: Station | None, session: ChargingSession | None) -> float:
    """Return the charging power of the latest session in kW."""
    if session and session.momentary_charging_speed_watts is not None:
        return round(session.momentary_charging_speed_watts / 1000, 3)
    return 0


def _session_start(
    station: Station | None, session: ChargingSession | None
) -> datetime | None:
    """Return the session start time as a timezone-aware datetime."""
    if not session or not session.start_date_time:
        return None
    try:
        return datetime.fromisoformat(session.start_date_time)
    except (ValueError, AttributeError):
        return None


def _firmware_version(
    station: Station | None, session: ChargingSession | None
) -> str | None:
    """Return the firmware version string."""
    return station.firmware_version if station else None


def _serial_number(
    station: Station | None, session: ChargingSession | None
) -> str | None:
    """Return the hardware serial number."""
    return station.serial_number if station else None


def _session_rfid(
    station: Station | None, session: ChargingSession | None
) -> str | None:
    """Return the RFID card serial number of the latest session."""
    if not session:
        return None
    return session.rfid_card_serial_number or None


def _session_rfid_attributes(session: ChargingSession | None) -> dict[str, Any]:
    """Return the RFID card ID of the latest session."""
    if not session or not session.rfid_card_id:
        return {}
    return {"rfid_card_id": session.rfid_card_id}


SENSORS: tuple[ElliSensorEntityDescription, ...] = (
    ElliSensorEntityDescription(
        key="last_session",
        translation_key="last_session",
        icon="mdi:ev-plug-type2",
        value_fn=_last_session_state,
        attrs_fn=_last_session_attributes,
    ),
    ElliSensorEntityDescription(
        key="session_energy",
        translation_key="session_energy",
        icon="mdi:battery-charging",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=_session_energy,
    ),
    ElliSensorEntityDescription(
        key="session_power",
        translation_key="session_power",
        icon="mdi:lightning-bolt",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        value_fn=_session_power,
    ),
    ElliSensorEntityDescription(
        key="session_start",
        translation_key="session_start",
        icon="mdi:clock-start",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_session_start,
    ),
    ElliSensorEntityDescription(
        key="firmware",
        translation_key="firmware",
        icon="mdi:chip",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_firmware_version,
    ),
    ElliSensorEntityDescription(
        key="serial_number",
        translation_key="serial_number",
        icon="mdi:identifier",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_serial_number,
    ),
    ElliSensorEntityDescription(
        key="session_rfid",
        translation_key="session_rfid",
        icon="mdi:card-account-details",
        value_fn=_session_rfid,
        attrs_fn=_session_rfid_attributes,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ElliConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Elli Charger sensors based on a config entry."""
    coordinator = entry.runtime_data
    known_stations: set[str] = set()
    known_cards: set[str] = set()

    @callback
    def add_new_entities() -> None:
        """Add the sensors of stations and cards this poll reported first."""
        new_stations = [
            station.id
            for station in coordinator.data.stations
            if station.id not in known_stations
        ]
        new_cards = [
            card.id
            for card in coordinator.data.rfid_cards
            if card.id not in known_cards
        ]
        if not new_stations and not new_cards:
            return
        known_stations.update(new_stations)
        known_cards.update(new_cards)

        entities: list[SensorEntity] = [
            ElliSensor(coordinator, station_id, description)
            for station_id in new_stations
            for description in SENSORS
        ]
        entities.extend(
            ElliRFIDCardSensor(coordinator, card_id) for card_id in new_cards
        )
        async_add_entities(entities)

    add_new_entities()
    entry.async_on_unload(coordinator.async_add_listener(add_new_entities))


class ElliSensor(ElliBaseEntity, SensorEntity):
    """A sensor of one wallbox, defined by its entity description."""

    entity_description: ElliSensorEntityDescription

    def __init__(
        self,
        coordinator: ElliDataUpdateCoordinator,
        station_id: str,
        description: ElliSensorEntityDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, station_id)
        self.entity_description = description
        self._attr_unique_id = f"{station_id}_{description.key}"

    @override
    @property
    def native_value(self) -> StateType | datetime:
        """Return the state of the sensor."""
        return self.entity_description.value_fn(
            self._get_station(), self._get_latest_session()
        )

    @override
    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return additional attributes, for the sensors that have any."""
        if (attrs_fn := self.entity_description.attrs_fn) is None:
            return None
        return attrs_fn(self._get_latest_session())


class ElliRFIDCardSensor(CoordinatorEntity[ElliDataUpdateCoordinator], SensorEntity):
    """Sensor representing an RFID card linked to the Elli account."""

    has_entity_name = True
    _attr_icon = "mdi:card-account-details"

    def __init__(self, coordinator: ElliDataUpdateCoordinator, card_id: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._card_id = card_id
        self._attr_unique_id = f"{card_id}_rfid_card"

    def _get_card(self) -> RFIDCard | None:
        """Return the RFID card object."""
        cards = self.coordinator.data.rfid_cards
        return next((c for c in cards if c.id == self._card_id), None)

    @override
    @property
    def available(self) -> bool:
        """Return False if coordinator failed or card is no longer present."""
        return super().available and self._get_card() is not None

    @property
    def name(self) -> str | None:
        """Return the card-specific name suffix."""
        card = self._get_card()
        if card:
            return f"RFID {card.number}"
        return f"RFID {self._card_id}"

    @property
    def native_value(self) -> str | None:
        """Return the card status."""
        card = self._get_card()
        return card.status if card else None

    @property
    def device_info(self) -> DeviceInfo:
        """Group RFID card sensors under an account-level device."""
        return DeviceInfo(
            identifiers={(DOMAIN, "account")},
            name="Elli Account",
            manufacturer="Elli",
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return additional card attributes."""
        card = self._get_card()
        if not card:
            return {}
        attrs: dict[str, Any] = {
            "card_id": card.id,
            "number": card.number,
        }
        if card.public_charging is not None:
            attrs["public_charging"] = card.public_charging
        if card.status:
            attrs["status"] = card.status
        if card.created_at:
            attrs["created_at"] = card.created_at
        if card.updated_at:
            attrs["updated_at"] = card.updated_at
        if card.tenant_name:
            attrs["tenant_name"] = card.tenant_name
        return attrs
