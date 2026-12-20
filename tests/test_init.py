"""Setup, token handling, entities and the service of the Elli Charger integration."""

from __future__ import annotations

import json
import logging
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from elli_client import ReauthenticationRequired
from elli_client.models import RFIDCard, Station
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.core import Context, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
    Unauthorized,
)
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.elli_charger_ha.binary_sensor import (
    BINARY_SENSORS,
    ElliBinarySensorEntityDescription,
    _has_active_session,
)
from custom_components.elli_charger_ha.const import (
    CONF_REFRESH_TOKEN,
    CONF_SCAN_INTERVAL,
    DOMAIN,
)
from custom_components.elli_charger_ha.sensor import (
    SENSORS,
    ElliRFIDCardSensor,
    ElliSensorEntityDescription,
    _last_session_state,
)

from .conftest import (
    CARD_ID,
    REFRESH_TOKEN,
    ROTATED_TOKEN,
    STATION_ID,
    SUBJECT,
    session,
    tokens,
)

SERVICE = "download_charging_records"

# State and extra attributes of every described entity for the conftest account.
# A float is compared numerically, like the states in test_setup_creates_entities.
SENSOR_STATES: dict[str, tuple[str | float, dict[str, Any]]] = {
    "last_session": (
        "charging",
        {
            "session_id": "session-1",
            "station_id": STATION_ID,
            "session_energy": 12.35,
            "session_power": 11.001,
            "lifecycle_state": "active",
            "charging_state": "charging",
            "rfid_card_id": CARD_ID,
            "rfid_card": "ELLI-0001",
            "start_time": "2026-11-07T10:00:00+00:00",
        },
    ),
    "session_energy": (12.35, {}),
    "session_power": (11.001, {}),
    "session_start": ("2026-11-07T10:00:00+00:00", {}),
    "firmware": ("2.0.0", {}),
    "serial_number": ("SN123", {}),
    "session_rfid": ("ELLI-0001", {"rfid_card_id": CARD_ID}),
}
BINARY_SENSOR_STATES: dict[str, str] = {"charging": STATE_ON, "connected": STATE_ON}

# English name and entity ID of every described entity. Both are what existing
# installations have, so they are spelled out here instead of read from the code.
ENTITY_NAMES: dict[str, tuple[str, str]] = {
    "last_session": ("Last Session", "sensor.elli_wallbox_garage_last_session"),
    "session_energy": ("Session Energy", "sensor.elli_wallbox_garage_session_energy"),
    "session_power": ("Session Power", "sensor.elli_wallbox_garage_session_power"),
    "session_start": ("Session Start", "sensor.elli_wallbox_garage_session_start"),
    "firmware": ("Firmware", "sensor.elli_wallbox_garage_firmware"),
    "serial_number": ("Serial Number", "sensor.elli_wallbox_garage_serial_number"),
    "session_rfid": (
        "Session RFID Card",
        "sensor.elli_wallbox_garage_session_rfid_card",
    ),
    "charging": ("Charging", "binary_sensor.elli_wallbox_garage_charging"),
    "connected": ("Connected", "binary_sensor.elli_wallbox_garage_connected"),
}
# The icon of every entity, as icons.json has to provide it.
ENTITY_ICONS: dict[str, dict[str, str]] = {
    "sensor": {
        "last_session": "mdi:ev-plug-type2",
        "session_energy": "mdi:battery-charging",
        "session_power": "mdi:lightning-bolt",
        "session_start": "mdi:clock-start",
        "firmware": "mdi:chip",
        "serial_number": "mdi:identifier",
        "session_rfid": "mdi:card-account-details",
        "rfid_card": "mdi:card-account-details",
    },
    "binary_sensor": {
        "charging": "mdi:ev-station",
        "connected": "mdi:ev-plug-type2",
    },
}
TRANSLATIONS = Path(__file__).parent.parent / "custom_components" / DOMAIN


def _state(hass: HomeAssistant, platform: str, unique_id: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)
    assert entity_id is not None, unique_id
    state = hass.states.get(entity_id)
    assert state is not None
    return state.state


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _reauth_sources(hass: HomeAssistant) -> list[str]:
    return [
        flow["context"]["source"] for flow in hass.config_entries.flow.async_progress()
    ]


async def test_setup_creates_entities(
    hass: HomeAssistant, client: MagicMock, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)

    assert config_entry.state is ConfigEntryState.LOADED
    assert _state(hass, "sensor", f"{STATION_ID}_last_session") == "charging"
    assert float(_state(hass, "sensor", f"{STATION_ID}_session_energy")) == 12.35
    assert float(_state(hass, "sensor", f"{STATION_ID}_session_power")) == 11.001
    assert _state(hass, "sensor", f"{STATION_ID}_serial_number") == "SN123"
    assert _state(hass, "sensor", f"{STATION_ID}_session_rfid") == "ELLI-0001"
    assert _state(hass, "sensor", f"{CARD_ID}_rfid_card") == "active"
    assert _state(hass, "binary_sensor", f"{STATION_ID}_charging") == STATE_ON
    assert _state(hass, "binary_sensor", f"{STATION_ID}_connected") == STATE_ON


async def test_later_stations_and_cards_get_entities(
    hass: HomeAssistant,
    client: MagicMock,
    config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A station or card that a later poll reports first needs no reload."""
    await _setup(hass, config_entry)
    coordinator = config_entry.runtime_data
    registry = er.async_get(hass)
    before = len(er.async_entries_for_config_entry(registry, config_entry.entry_id))
    assert before == len(SENSORS) + len(BINARY_SENSORS) + 1

    client.get_stations.return_value = [
        *client.get_stations.return_value,
        Station(id="station-2", name="Carport", serial_number="SN456"),
    ]
    client.get_rfid_cards.return_value = [
        *client.get_rfid_cards.return_value,
        RFIDCard(id="card-2", number="ELLI-0002", status="blocked"),
    ]
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert _state(hass, "sensor", "station-2_serial_number") == "SN456"
    assert _state(hass, "sensor", "station-2_last_session") == "idle"
    assert _state(hass, "binary_sensor", "station-2_connected") == STATE_OFF
    assert _state(hass, "sensor", "card-2_rfid_card") == "blocked"
    assert _state(hass, "sensor", f"{STATION_ID}_serial_number") == "SN123"
    after = len(er.async_entries_for_config_entry(registry, config_entry.entry_id))
    assert after == 2 * (len(SENSORS) + len(BINARY_SENSORS)) + 2

    # Further polls with the same account must not add anything again
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert "does not generate unique IDs" not in caplog.text
    assert (
        len(er.async_entries_for_config_entry(registry, config_entry.entry_id)) == after
    )


def test_every_description_has_an_expected_state() -> None:
    assert {description.key for description in SENSORS} == set(SENSOR_STATES)
    assert {description.key for description in BINARY_SENSORS} == set(
        BINARY_SENSOR_STATES
    )
    assert set(SENSOR_STATES) | set(BINARY_SENSOR_STATES) == set(ENTITY_NAMES)


@pytest.mark.parametrize(
    "file", ["strings.json", "translations/en.json", "translations/de.json"]
)
def test_every_description_is_translated(file: str) -> None:
    """Each description names itself through its translation key."""
    entity = json.loads((TRANSLATIONS / file).read_text(encoding="utf-8"))["entity"]

    for platform, descriptions in (
        ("sensor", SENSORS),
        ("binary_sensor", BINARY_SENSORS),
    ):
        assert set(entity[platform]) == {d.translation_key for d in descriptions}
        for description in descriptions:
            assert description.translation_key == description.key
            name = entity[platform][description.key]["name"]
            assert name
            if not file.endswith("de.json"):
                assert name == ENTITY_NAMES[description.key][0]


@pytest.mark.parametrize("description", SENSORS, ids=lambda d: d.key)
async def test_sensor_descriptions(
    hass: HomeAssistant,
    client: MagicMock,
    config_entry: MockConfigEntry,
    description: ElliSensorEntityDescription,
) -> None:
    await _setup(hass, config_entry)
    expected_state, expected_attributes = SENSOR_STATES[description.key]

    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(
        "sensor", DOMAIN, f"{STATION_ID}_{description.key}"
    )
    assert entity_id == ENTITY_NAMES[description.key][1]
    registry_entry = registry.async_get(entity_id)
    assert registry_entry is not None
    assert registry_entry.original_name == ENTITY_NAMES[description.key][0]
    assert registry_entry.translation_key == description.key
    assert registry_entry.entity_category is description.entity_category
    assert registry_entry.disabled_by is None

    state = hass.states.get(entity_id)
    assert state is not None
    if isinstance(expected_state, float):
        assert float(state.state) == expected_state
    else:
        assert state.state == expected_state
    assert "icon" not in state.attributes
    assert state.attributes.get("device_class") == description.device_class
    assert state.attributes.get("state_class") == description.state_class
    assert (
        state.attributes.get("unit_of_measurement")
        == description.native_unit_of_measurement
    )
    for key, value in expected_attributes.items():
        assert state.attributes[key] == value
    if description.attrs_fn is None:
        assert "session_id" not in state.attributes
        assert "rfid_card_id" not in state.attributes


@pytest.mark.parametrize("description", BINARY_SENSORS, ids=lambda d: d.key)
async def test_binary_sensor_descriptions(
    hass: HomeAssistant,
    client: MagicMock,
    config_entry: MockConfigEntry,
    description: ElliBinarySensorEntityDescription,
) -> None:
    await _setup(hass, config_entry)

    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(
        "binary_sensor", DOMAIN, f"{STATION_ID}_{description.key}"
    )
    assert entity_id == ENTITY_NAMES[description.key][1]
    registry_entry = registry.async_get(entity_id)
    assert registry_entry is not None
    assert registry_entry.original_name == ENTITY_NAMES[description.key][0]
    assert registry_entry.translation_key == description.key
    assert registry_entry.entity_category is None

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == BINARY_SENSOR_STATES[description.key]
    assert "icon" not in state.attributes
    assert state.attributes.get("device_class") == description.device_class


def test_icons_file_covers_every_entity() -> None:
    """The icons come from icons.json, looked up by platform and translation key."""
    icons = json.loads((TRANSLATIONS / "icons.json").read_text(encoding="utf-8"))

    assert icons == {
        "entity": {
            platform: {key: {"default": icon} for key, icon in keys.items()}
            for platform, keys in ENTITY_ICONS.items()
        }
    }
    assert set(ENTITY_ICONS["sensor"]) == {d.translation_key for d in SENSORS} | {
        ElliRFIDCardSensor._attr_translation_key
    }
    assert set(ENTITY_ICONS["binary_sensor"]) == {
        d.translation_key for d in BINARY_SENSORS
    }


async def test_rfid_card_keeps_its_name(
    hass: HomeAssistant, client: MagicMock, config_entry: MockConfigEntry
) -> None:
    """The card is named after its number, which no translation can provide."""
    await _setup(hass, config_entry)

    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{CARD_ID}_rfid_card")
    assert entity_id == "sensor.elli_account_rfid_elli_0001"
    registry_entry = registry.async_get(entity_id)
    assert registry_entry is not None
    assert registry_entry.original_name == "RFID ELLI-0001"
    assert registry_entry.translation_key == "rfid_card"
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes["friendly_name"] == "Elli Account RFID ELLI-0001"


LEGACY_ACCOUNT = (DOMAIN, "account")
ACCOUNT = (DOMAIN, f"account_{SUBJECT}")


def _legacy_account_device(
    hass: HomeAssistant, entry: MockConfigEntry, card_id: str, object_id: str
) -> tuple[dr.DeviceEntry, str]:
    """Register what an earlier version left: the device and a card sensor on it."""
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={LEGACY_ACCOUNT},
        name="Elli Account",
        manufacturer="Elli",
    )
    entity = er.async_get(hass).async_get_or_create(
        "sensor",
        DOMAIN,
        f"{card_id}_rfid_card",
        config_entry=entry,
        device_id=device.id,
        suggested_object_id=object_id,
    )
    return device, entity.entity_id


async def test_new_account_gets_its_own_device(
    hass: HomeAssistant, client: MagicMock, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)

    devices = dr.async_get(hass)
    device = devices.async_get_device_by_identifier(ACCOUNT, config_entry.entry_id)
    assert device is not None
    assert device.name == "Elli Account"
    assert (
        devices.async_get_device_by_identifier(LEGACY_ACCOUNT, config_entry.entry_id)
        is None
    )
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{CARD_ID}_rfid_card")
    assert entity_id == "sensor.elli_account_rfid_elli_0001"
    registry_entry = registry.async_get(entity_id)
    assert registry_entry is not None
    assert registry_entry.device_id == device.id


async def test_existing_account_device_is_kept(
    hass: HomeAssistant, client: MagicMock, config_entry: MockConfigEntry
) -> None:
    """The device keeps its ID, area and name; only its identifier is replaced."""
    config_entry.add_to_hass(hass)
    old, entity_id = _legacy_account_device(hass, config_entry, CARD_ID, "my_card")
    area = ar.async_get(hass).async_create("Garage")
    devices = dr.async_get(hass)
    devices.async_update_device(old.id, area_id=area.id, name_by_user="My Elli")

    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.LOADED
    device = devices.async_get_device_by_identifier(ACCOUNT, config_entry.entry_id)
    assert device is not None
    assert device.id == old.id
    assert device.identifiers == {ACCOUNT}
    assert device.area_id == area.id
    assert device.name_by_user == "My Elli"
    assert len(dr.async_entries_for_config_entry(devices, config_entry.entry_id)) == 2
    registry = er.async_get(hass)
    assert entity_id == "sensor.my_card"
    assert (
        registry.async_get_entity_id("sensor", DOMAIN, f"{CARD_ID}_rfid_card")
        == entity_id
    )
    registry_entry = registry.async_get(entity_id)
    assert registry_entry is not None
    assert registry_entry.device_id == old.id
    assert _state(hass, "sensor", f"{CARD_ID}_rfid_card") == "active"

    # A reload finds the device migrated and leaves it alone
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    device = devices.async_get_device_by_identifier(ACCOUNT, config_entry.entry_id)
    assert device is not None
    assert device.id == old.id
    assert len(dr.async_entries_for_config_entry(devices, config_entry.entry_id)) == 2


async def test_two_accounts_keep_their_own_devices(
    hass: HomeAssistant, client: MagicMock, config_entry: MockConfigEntry
) -> None:
    """Both accounts had a device with the same identifier; each keeps its own."""
    other = MagicMock()
    other.refresh.return_value = tokens("refresh-other", "other-subject")
    other.get_charging_sessions.return_value = []
    other.get_stations.return_value = [Station(id="station-2", name="Carport")]
    other.get_firmware_info.return_value = []
    other.get_rfid_cards.return_value = [
        RFIDCard(id="card-2", number="ELLI-0002", status="active")
    ]
    other_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Elli",
        unique_id="other-subject",
        version=2,
        data={CONF_REFRESH_TOKEN: "refresh-other"},
    )
    config_entry.add_to_hass(hass)
    first, first_entity = _legacy_account_device(hass, config_entry, CARD_ID, "card_a")

    with patch(
        "custom_components.elli_charger_ha.ElliAPIClient", side_effect=[client, other]
    ):
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
        other_entry.add_to_hass(hass)
        second, second_entity = _legacy_account_device(
            hass, other_entry, "card-2", "card_b"
        )
        assert first.id != second.id
        await hass.config_entries.async_setup(other_entry.entry_id)
        await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.LOADED
    assert other_entry.state is ConfigEntryState.LOADED
    devices = dr.async_get(hass)
    registry = er.async_get(hass)
    for entry, subject, old, entity_id in (
        (config_entry, SUBJECT, first, first_entity),
        (other_entry, "other-subject", second, second_entity),
    ):
        device = devices.async_get_device_by_identifier(
            (DOMAIN, f"account_{subject}"), entry.entry_id
        )
        assert device is not None
        assert device.id == old.id
        assert device.identifiers == {(DOMAIN, f"account_{subject}")}
        assert (
            devices.async_get_device_by_identifier(LEGACY_ACCOUNT, entry.entry_id)
            is None
        )
        registry_entry = registry.async_get(entity_id)
        assert registry_entry is not None
        assert registry_entry.device_id == old.id
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == "active"


async def test_entry_without_unique_id_keeps_the_former_device(
    hass: HomeAssistant, client: MagicMock
) -> None:
    """Without an account subject there is nothing to build the identifier from."""
    entry = MockConfigEntry(
        domain=DOMAIN, version=2, data={CONF_REFRESH_TOKEN: REFRESH_TOKEN}
    )
    entry.add_to_hass(hass)
    old, entity_id = _legacy_account_device(hass, entry, CARD_ID, "my_card")

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    devices = dr.async_get(hass)
    device = devices.async_get_device_by_identifier(LEGACY_ACCOUNT, entry.entry_id)
    assert device is not None
    assert device.id == old.id
    registry_entry = er.async_get(hass).async_get(entity_id)
    assert registry_entry is not None
    assert registry_entry.device_id == old.id


async def test_account_device_after_a_return_to_an_older_version(
    hass: HomeAssistant, client: MagicMock, config_entry: MockConfigEntry
) -> None:
    """An older version adds a device with the former identifier next to the
    migrated one. The migrated device is used again and setup does not fail.
    """
    config_entry.add_to_hass(hass)
    devices = dr.async_get(hass)
    migrated = devices.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={ACCOUNT},
        name="Elli Account",
        manufacturer="Elli",
    )
    interim, entity_id = _legacy_account_device(hass, config_entry, CARD_ID, "my_card")

    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.LOADED
    device = devices.async_get_device_by_identifier(ACCOUNT, config_entry.entry_id)
    assert device is not None
    assert device.id == migrated.id
    kept = devices.async_get_device_by_identifier(LEGACY_ACCOUNT, config_entry.entry_id)
    assert kept is not None
    assert kept.id == interim.id
    registry_entry = er.async_get(hass).async_get(entity_id)
    assert registry_entry is not None
    assert registry_entry.device_id == migrated.id


async def test_entities_follow_the_session(
    hass: HomeAssistant, client: MagicMock, config_entry: MockConfigEntry
) -> None:
    """Without a session the described entities fall back to their idle values."""
    client.get_charging_sessions.return_value = []

    await _setup(hass, config_entry)

    assert _state(hass, "sensor", f"{STATION_ID}_last_session") == "idle"
    assert _state(hass, "sensor", f"{STATION_ID}_session_energy") == STATE_UNKNOWN
    assert float(_state(hass, "sensor", f"{STATION_ID}_session_power")) == 0
    assert _state(hass, "sensor", f"{STATION_ID}_session_start") == STATE_UNKNOWN
    assert _state(hass, "sensor", f"{STATION_ID}_session_rfid") == STATE_UNKNOWN
    assert _state(hass, "binary_sensor", f"{STATION_ID}_charging") == STATE_OFF
    assert _state(hass, "binary_sensor", f"{STATION_ID}_connected") == STATE_OFF


async def test_latest_session_is_chosen_by_start_time(
    hass: HomeAssistant, client: MagicMock, config_entry: MockConfigEntry
) -> None:
    """The API promises no order, so the newest session need not come first."""
    client.get_charging_sessions.return_value = [
        session(
            id="older",
            start_date_time="2026-11-06T08:00:00Z",
            lifecycle_state="completed",
            charging_state="completed",
        ),
        session(id="other", station_id="station-2"),
        session(id="newest", start_date_time="2026-11-07T10:00:00+00:00"),
        session(
            id="old",
            start_date_time="2026-11-05T23:30:00+02:00",
            lifecycle_state="completed",
            charging_state="completed",
        ),
    ]

    await _setup(hass, config_entry)

    entity_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{STATION_ID}_last_session"
    )
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "charging"
    assert state.attributes["session_id"] == "newest"
    assert _state(hass, "binary_sensor", f"{STATION_ID}_connected") == STATE_ON


@pytest.mark.parametrize(
    ("lifecycle_state", "connected"),
    [
        ("active", True),
        ("ACTIVE", True),
        ("Active", True),
        ("completed", False),
        ("COMPLETED", False),
        ("", False),
        (None, False),
    ],
)
def test_connected_ignores_the_case_of_the_lifecycle_state(
    lifecycle_state: str | None, connected: bool
) -> None:
    assert _has_active_session(session(lifecycle_state=lifecycle_state)) is connected
    assert _has_active_session(None) is False


def test_last_session_without_a_state_has_no_value() -> None:
    """No state is None, not a made-up text that mimics the reserved "unknown"."""
    stateless = session(charging_state=None, lifecycle_state=None)

    assert _last_session_state(None, stateless) is None
    assert _last_session_state(None, session(charging_state=None)) == "active"
    assert _last_session_state(None, None) == "idle"


async def test_missing_serial_number_is_unknown(
    hass: HomeAssistant, client: MagicMock, config_entry: MockConfigEntry
) -> None:
    """A station without a serial number must not show the text "None"."""
    client.get_stations.return_value = [Station(id=STATION_ID, name="Garage")]

    await _setup(hass, config_entry)

    assert _state(hass, "sensor", f"{STATION_ID}_serial_number") == STATE_UNKNOWN


async def test_firmware_endpoint_enriches_the_station(
    hass: HomeAssistant, client: MagicMock, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)

    assert _state(hass, "sensor", f"{STATION_ID}_firmware") == "2.0.0"
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, STATION_ID), config_entry.entry_id
    )
    assert device is not None
    assert device.name == "Elli Wallbox Garage"
    assert device.sw_version == "2.0.0"


async def test_optional_endpoints_may_fail(
    hass: HomeAssistant, client: MagicMock, config_entry: MockConfigEntry
) -> None:
    """Firmware details and RFID cards are extras; their outage keeps the station."""
    client.get_firmware_info.side_effect = ValueError("500 FETCH_FIRMWARE_FAILURE")
    client.get_rfid_cards.side_effect = ValueError("503")

    await _setup(hass, config_entry)

    assert config_entry.state is ConfigEntryState.LOADED
    assert _state(hass, "sensor", f"{STATION_ID}_firmware") == "1.0.0"
    registry = er.async_get(hass)
    assert (
        registry.async_get_entity_id("sensor", DOMAIN, f"{CARD_ID}_rfid_card") is None
    )


async def test_optional_endpoint_outage_keeps_cards_and_warns_once(
    hass: HomeAssistant,
    client: MagicMock,
    config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An outage keeps the known RFID cards and is warned about once."""
    caplog.set_level(logging.DEBUG, logger="custom_components.elli_charger_ha")
    await _setup(hass, config_entry)
    coordinator = config_entry.runtime_data
    cards = client.get_rfid_cards.return_value
    firmware = client.get_firmware_info.return_value

    def records(level: int, text: str) -> int:
        return sum(
            record.levelno == level and text in record.getMessage()
            for record in caplog.records
        )

    client.get_rfid_cards.side_effect = ValueError("503")
    client.get_firmware_info.side_effect = ValueError("500 FETCH_FIRMWARE_FAILURE")
    await coordinator.async_refresh()
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert coordinator.last_update_success
    assert _state(hass, "sensor", f"{CARD_ID}_rfid_card") == "active"
    assert records(logging.WARNING, "Could not fetch RFID cards") == 1
    assert records(logging.WARNING, "Could not fetch firmware info") == 1
    assert records(logging.DEBUG, "Still could not fetch RFID cards") == 1
    assert records(logging.DEBUG, "Still could not fetch firmware info") == 1

    client.get_rfid_cards.side_effect = None
    client.get_rfid_cards.return_value = cards
    client.get_firmware_info.side_effect = None
    client.get_firmware_info.return_value = firmware
    await coordinator.async_refresh()

    assert records(logging.INFO, "Fetching RFID cards works again") == 1
    assert records(logging.INFO, "Fetching firmware info works again") == 1


async def test_v1_entry_is_migrated_and_starts_reauth(
    hass: HomeAssistant, client: MagicMock
) -> None:
    """A v1 entry held email and password; it needs the browser authorization."""
    entry = MockConfigEntry(
        domain=DOMAIN, version=1, data={"email": "x", "password": "y"}
    )

    await _setup(hass, entry)

    assert entry.version == 2
    assert entry.data == {}
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert _reauth_sources(hass) == [SOURCE_REAUTH]


async def test_revoked_refresh_token_starts_reauth(
    hass: HomeAssistant, client: MagicMock, config_entry: MockConfigEntry
) -> None:
    client.refresh.side_effect = ReauthenticationRequired("revoked")

    await _setup(hass, config_entry)

    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    assert _reauth_sources(hass) == [SOURCE_REAUTH]


async def test_refresh_failure_retries_setup(
    hass: HomeAssistant, client: MagicMock, config_entry: MockConfigEntry
) -> None:
    client.refresh.side_effect = OSError("offline")

    await _setup(hass, config_entry)

    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    client.close.assert_called_once()


async def test_rotated_refresh_token_is_persisted(
    hass: HomeAssistant, client: MagicMock, config_entry: MockConfigEntry
) -> None:
    client.refresh.return_value = tokens(ROTATED_TOKEN)

    await _setup(hass, config_entry)

    client.refresh.assert_called_once_with(REFRESH_TOKEN)
    assert config_entry.data[CONF_REFRESH_TOKEN] == ROTATED_TOKEN
    assert config_entry.state is ConfigEntryState.LOADED


@pytest.mark.parametrize(
    ("error", "refreshes"),
    [
        (ValueError("API request failed: 401 Unauthorized"), 2),
        (TimeoutError("timed out"), 1),
    ],
)
async def test_only_auth_errors_renew_the_token(
    hass: HomeAssistant,
    client: MagicMock,
    config_entry: MockConfigEntry,
    error: Exception,
    refreshes: int,
) -> None:
    """A 401 renews the access token once; a timeout must not burn a rotation."""
    await _setup(hass, config_entry)
    coordinator = config_entry.runtime_data
    sessions = client.get_charging_sessions.return_value
    client.get_charging_sessions.side_effect = [error, sessions]

    await coordinator.async_refresh()

    assert client.refresh.call_count == refreshes
    assert coordinator.last_update_success is (refreshes == 2)


async def test_token_rotation_at_runtime_does_not_reload(
    hass: HomeAssistant, client: MagicMock, config_entry: MockConfigEntry
) -> None:
    """Writing the rotated token to the entry must leave the entry loaded as is."""
    await _setup(hass, config_entry)
    coordinator = config_entry.runtime_data
    sessions = client.get_charging_sessions.return_value
    client.get_charging_sessions.side_effect = [
        ValueError("API request failed: 401 Unauthorized"),
        sessions,
    ]
    client.refresh.return_value = tokens(ROTATED_TOKEN)

    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert config_entry.data[CONF_REFRESH_TOKEN] == ROTATED_TOKEN
    assert coordinator.last_update_success
    assert config_entry.state is ConfigEntryState.LOADED
    assert config_entry.runtime_data is coordinator
    assert client.refresh.call_count == 2
    client.close.assert_not_called()


async def test_options_flow_reloads_with_the_new_interval(
    hass: HomeAssistant, client: MagicMock, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    old_coordinator = config_entry.runtime_data
    assert old_coordinator.update_interval == timedelta(minutes=5)

    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SCAN_INTERVAL: 15}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.state is ConfigEntryState.LOADED
    coordinator = config_entry.runtime_data
    assert coordinator is not old_coordinator
    assert coordinator.update_interval == timedelta(minutes=15)
    client.close.assert_called_once()


async def test_options_flow_without_a_change_does_not_reload(
    hass: HomeAssistant, client: MagicMock
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=2,
        data={CONF_REFRESH_TOKEN: REFRESH_TOKEN},
        options={CONF_SCAN_INTERVAL: 15},
    )
    await _setup(hass, entry)
    coordinator = entry.runtime_data

    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SCAN_INTERVAL: 15}
    )
    await hass.async_block_till_done()

    assert entry.runtime_data is coordinator
    client.close.assert_not_called()


async def test_service_writes_the_pdf(
    hass: HomeAssistant,
    client: MagicMock,
    config_entry: MockConfigEntry,
    tmp_path: Path,
) -> None:
    client.get_charging_records_pdf.return_value = b"%PDF-1.7"
    await _setup(hass, config_entry)
    hass.config.allowlist_external_dirs = {str(tmp_path)}
    output = tmp_path / "records.pdf"

    await hass.services.async_call(
        DOMAIN,
        SERVICE,
        {
            "station_id": STATION_ID,
            "rfid_card_id": CARD_ID,
            "created_at_after": "2026-10-01",
            "created_at_before": "2026-11-01",
            "output_path": str(output),
        },
        blocking=True,
    )

    assert output.read_bytes() == b"%PDF-1.7"
    client.get_charging_records_pdf.assert_called_once_with(
        STATION_ID, CARD_ID, "2026-10-01", "2026-11-01", "Europe/Berlin"
    )


async def test_service_uses_the_account_of_the_station(
    hass: HomeAssistant,
    client: MagicMock,
    config_entry: MockConfigEntry,
    tmp_path: Path,
) -> None:
    """With several accounts the download goes through the one owning the station."""
    other = MagicMock()
    other.refresh.return_value = tokens("refresh-other", "other-subject")
    other.get_charging_sessions.return_value = []
    other.get_stations.return_value = [Station(id="station-2", name="Carport")]
    other.get_firmware_info.return_value = []
    other.get_rfid_cards.return_value = []
    other.get_charging_records_pdf.return_value = b"%PDF-other"
    other_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Elli",
        unique_id="other-subject",
        version=2,
        data={CONF_REFRESH_TOKEN: "refresh-other"},
    )
    with patch(
        "custom_components.elli_charger_ha.ElliAPIClient", side_effect=[client, other]
    ):
        await _setup(hass, config_entry)
        await _setup(hass, other_entry)
    hass.config.allowlist_external_dirs = {str(tmp_path)}
    output = tmp_path / "records.pdf"

    await hass.services.async_call(
        DOMAIN,
        SERVICE,
        {**_download(str(output)), "station_id": "station-2"},
        blocking=True,
    )

    assert output.read_bytes() == b"%PDF-other"
    client.get_charging_records_pdf.assert_not_called()

    with pytest.raises(ServiceValidationError, match="station-3"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE,
            {**_download(str(output)), "station_id": "station-3"},
            blocking=True,
        )


async def test_service_defaults_to_the_configuration_directory(
    hass: HomeAssistant,
    client: MagicMock,
    config_entry: MockConfigEntry,
    tmp_path: Path,
) -> None:
    """Without output_path the PDF goes into the real configuration directory."""
    client.get_charging_records_pdf.return_value = b"%PDF-1.7"
    await _setup(hass, config_entry)
    hass.config.config_dir = str(tmp_path)

    await hass.services.async_call(
        DOMAIN,
        SERVICE,
        {
            "station_id": STATION_ID,
            "rfid_card_id": CARD_ID,
            "created_at_after": "2026-10-01",
            "created_at_before": "2026-11-01",
        },
        blocking=True,
    )

    assert (tmp_path / "charging_records.pdf").read_bytes() == b"%PDF-1.7"


async def test_unload_closes_the_client(
    hass: HomeAssistant, client: MagicMock, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)

    assert await hass.config_entries.async_unload(config_entry.entry_id)

    assert config_entry.state is ConfigEntryState.NOT_LOADED
    client.close.assert_called_once()


def _download(output: str) -> dict[str, str]:
    return {
        "station_id": STATION_ID,
        "rfid_card_id": CARD_ID,
        "created_at_after": "2026-10-01",
        "created_at_before": "2026-11-01",
        "output_path": output,
    }


@pytest.mark.parametrize(
    ("relative", "message"),
    [("records.txt", "must end in .pdf"), ("../outside.pdf", "must be inside")],
)
async def test_service_refuses_other_files_and_places(
    hass: HomeAssistant,
    client: MagicMock,
    config_entry: MockConfigEntry,
    tmp_path: Path,
    relative: str,
    message: str,
) -> None:
    """The caller names the file, so only a .pdf in an allowed place is written."""
    await _setup(hass, config_entry)
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    hass.config.allowlist_external_dirs = {str(allowed)}

    with pytest.raises(ServiceValidationError, match=message):
        await hass.services.async_call(
            DOMAIN, SERVICE, _download(str(allowed / relative)), blocking=True
        )

    client.get_charging_records_pdf.assert_not_called()


async def test_service_needs_an_admin(
    hass: HomeAssistant,
    client: MagicMock,
    config_entry: MockConfigEntry,
    hass_read_only_user,
    tmp_path: Path,
) -> None:
    await _setup(hass, config_entry)
    hass.config.allowlist_external_dirs = {str(tmp_path)}

    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            SERVICE,
            _download(str(tmp_path / "records.pdf")),
            blocking=True,
            context=Context(user_id=hass_read_only_user.id),
        )

    assert not (tmp_path / "records.pdf").exists()


async def test_service_without_a_loaded_account(
    hass: HomeAssistant,
    client: MagicMock,
    config_entry: MockConfigEntry,
    tmp_path: Path,
) -> None:
    await _setup(hass, config_entry)
    await hass.config_entries.async_unload(config_entry.entry_id)
    hass.config.allowlist_external_dirs = {str(tmp_path)}

    with pytest.raises(ServiceValidationError, match="No Elli account"):
        await hass.services.async_call(
            DOMAIN, SERVICE, _download(str(tmp_path / "records.pdf")), blocking=True
        )


async def test_service_renews_a_rejected_access_token(
    hass: HomeAssistant,
    client: MagicMock,
    config_entry: MockConfigEntry,
    tmp_path: Path,
) -> None:
    """An expired access token is renewed once, like in the coordinator's poll."""
    await _setup(hass, config_entry)
    hass.config.allowlist_external_dirs = {str(tmp_path)}
    output = tmp_path / "records.pdf"
    client.get_charging_records_pdf.side_effect = [
        ValueError("Failed to get charging records PDF: 401 - Unauthorized"),
        b"%PDF-1.7",
    ]

    await hass.services.async_call(
        DOMAIN, SERVICE, _download(str(output)), blocking=True
    )

    assert output.read_bytes() == b"%PDF-1.7"
    assert client.refresh.call_count == 2
    assert client.get_charging_records_pdf.call_count == 2


@pytest.mark.parametrize(
    "error",
    [
        ValueError("Failed to get charging records PDF: 500 - Internal Server Error"),
        TimeoutError("timed out"),
    ],
)
async def test_service_reports_a_failed_download(
    hass: HomeAssistant,
    client: MagicMock,
    config_entry: MockConfigEntry,
    tmp_path: Path,
    error: Exception,
) -> None:
    """Other failures are not retried and reach the caller as a service error."""
    await _setup(hass, config_entry)
    hass.config.allowlist_external_dirs = {str(tmp_path)}
    output = tmp_path / "records.pdf"
    client.get_charging_records_pdf.side_effect = error

    with pytest.raises(HomeAssistantError, match="Could not download"):
        await hass.services.async_call(
            DOMAIN, SERVICE, _download(str(output)), blocking=True
        )

    assert not output.exists()
    assert client.refresh.call_count == 1
    assert client.get_charging_records_pdf.call_count == 1


async def test_diagnostics_hide_token_and_identifiers(
    hass: HomeAssistant, client: MagicMock, config_entry: MockConfigEntry
) -> None:
    from custom_components.elli_charger_ha.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    await _setup(hass, config_entry)

    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)

    assert REFRESH_TOKEN not in str(diagnostics)
    assert STATION_ID not in str(diagnostics)
    assert "SN123" not in str(diagnostics)
    station = diagnostics["data"]["stations"][0]
    assert station["model"] == "Elli Wallbox Pro"
    assert station["firmware_version"] == "2.0.0"
