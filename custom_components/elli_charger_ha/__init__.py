"""The Elli Charger integration."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic
from typing import Any, override

import probatio
from elli_client import (
    AuthenticationError,
    ElliAPIClient,
    ReauthenticationRequired,
)
from elli_client.models import ChargingSession, RFIDCard, Station
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.helpers.typing import ConfigType
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
    UpdateFailed,
)

from .const import (
    CONF_REFRESH_TOKEN,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

# The Elli API returns fractional watts; patch the model to accept float.
# pydantic rebuilds from model_fields, not __annotations__, so patch the field.
ChargingSession.model_fields["momentary_charging_speed_watts"].annotation = float | None
ChargingSession.model_rebuild(force=True)

PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BINARY_SENSOR]

type ElliConfigEntry = ConfigEntry[ElliDataUpdateCoordinator]


@dataclass(frozen=True, slots=True)
class ElliData:
    """What one poll of the Elli account returned."""

    sessions: list[ChargingSession]
    stations: list[Station]
    rfid_cards: list[RFIDCard]


CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

# What the device of the RFID cards was identified by for every account
LEGACY_ACCOUNT_IDENTIFIER = (DOMAIN, "account")

SERVICE_DOWNLOAD_CHARGING_RECORDS = "download_charging_records"
_DEFAULT_PDF_NAME = "charging_records.pdf"
_DOWNLOAD_SCHEMA = probatio.Schema(
    {
        probatio.Required("station_id"): str,
        probatio.Required("rfid_card_id"): str,
        probatio.Required("created_at_after"): str,
        probatio.Required("created_at_before"): str,
        probatio.Optional("pdf_timezone", default="Europe/Berlin"): str,
        probatio.Optional("output_path"): str,
    }
)


def _is_auth_error(err: BaseException) -> bool:
    """Return True if an error means the access token has to be renewed.

    The client raises a plain ValueError for API failures, so the HTTP status
    can only be recovered from the message text. Anything else -- a timeout in
    particular -- must not trigger a token refresh: that would burn a refresh
    token rotation and repeat the whole request round for nothing.
    """
    if isinstance(err, AuthenticationError):
        return True
    if not isinstance(err, ValueError):
        return False
    message = str(err)
    return "Not authenticated" in message or ": 401 " in message


def account_device_identifier(entry: ConfigEntry) -> tuple[str, str]:
    """Return what identifies the device that groups the RFID cards of an account.

    Built from the entry's unique ID, the account's subject. An entry that has
    none yet -- set up before unique IDs existed, it gets one with the next
    re-authentication -- keeps the former identifier until then, so that its
    device is not replaced twice.
    """
    if entry.unique_id is None:
        return LEGACY_ACCOUNT_IDENTIFIER
    return (DOMAIN, f"account_{entry.unique_id}")


@callback
def _async_migrate_account_device(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Give the account device of an existing installation its own identifier.

    Replacing the identifier in place keeps the device, and with it its area,
    the name the user gave it and the entities linked to it.
    """
    identifier = account_device_identifier(entry)
    if identifier == LEGACY_ACCOUNT_IDENTIFIER:
        return
    registry = dr.async_get(hass)
    device = registry.async_get_device_by_identifier(
        LEGACY_ACCOUNT_IDENTIFIER, entry.entry_id
    )
    if device is None:
        return
    if registry.async_get_device_by_identifier(identifier, entry.entry_id):
        # Only after a return to an older version and back: that version
        # created a second device. The migrated one is used again.
        _LOGGER.debug("Account device was migrated before, leaving %s", device.id)
        return
    registry.async_update_device(device.id, new_identifiers={identifier})


def _session_start_time(session: ChargingSession) -> datetime:
    """Return when a session started, as a comparable timezone-aware datetime."""
    try:
        start = datetime.fromisoformat(session.start_date_time)
    except ValueError:
        return datetime.min.replace(tzinfo=UTC)
    return start if start.tzinfo else start.replace(tzinfo=UTC)


def _checked_pdf_path(hass: HomeAssistant, raw_path: str) -> Path:
    """Return where the PDF may be written, or refuse the path.

    The service writes a file the caller names, so it only accepts a .pdf
    inside the configuration directory or a directory Home Assistant allows
    for external files.
    """
    path = Path(raw_path).resolve()
    config_dir = Path(hass.config.config_dir).resolve()
    if path.suffix.lower() != ".pdf":
        raise ServiceValidationError("output_path must end in .pdf")
    if not (path.is_relative_to(config_dir) or hass.config.is_allowed_path(str(path))):
        raise ServiceValidationError(
            "output_path must be inside the configuration directory or a "
            "directory listed in allowlist_external_dirs"
        )
    return path


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the integration's service."""

    async def handle_download_charging_records(call: ServiceCall) -> None:
        """Download a PDF of charging records and write it to a file."""
        entries = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            raise ServiceValidationError("No Elli account is set up")
        station_id: str = call.data["station_id"]
        coordinator: ElliDataUpdateCoordinator | None = next(
            (
                entry.runtime_data
                for entry in entries
                if any(s.id == station_id for s in entry.runtime_data.data.stations)
            ),
            None,
        )
        if coordinator is None:
            raise ServiceValidationError(
                f"No configured Elli account has a station with the ID {station_id}"
            )
        # Resolving and checking the path touches the file system
        output_path = await hass.async_add_executor_job(
            _checked_pdf_path,
            hass,
            call.data.get("output_path") or hass.config.path(_DEFAULT_PDF_NAME),
        )
        pdf_bytes = await coordinator.async_download_charging_records(
            station_id,
            call.data["rfid_card_id"],
            call.data["created_at_after"],
            call.data["created_at_before"],
            call.data["pdf_timezone"],
        )
        await hass.async_add_executor_job(output_path.write_bytes, pdf_bytes)
        _LOGGER.info("Charging records PDF written to %s", output_path)

    # Writes a file on the host: administrators only
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_DOWNLOAD_CHARGING_RECORDS,
        handle_download_charging_records,
        schema=_DOWNLOAD_SCHEMA,
    )
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate an old config entry.

    Version 1 stored an email and password. Elli now requires an interactive
    browser authorization, so those credentials cannot be converted into a
    refresh token here; the entry is stripped and setup triggers re-auth.
    """
    if entry.version == 1:
        hass.config_entries.async_update_entry(entry, data={}, version=2)

    return True


async def async_setup_entry(hass: HomeAssistant, entry: ElliConfigEntry) -> bool:
    """Set up Elli Charger from a config entry."""
    refresh_token = entry.data.get(CONF_REFRESH_TOKEN)
    if not refresh_token:
        raise ConfigEntryAuthFailed("Browser authorization required")

    client = await hass.async_add_executor_job(ElliAPIClient)

    scan_interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    coordinator = ElliDataUpdateCoordinator(
        hass, client, entry, timedelta(minutes=scan_interval)
    )

    try:
        # Get an access token up front, so the first poll does not have to run
        # into a deliberate "not authenticated" failure to obtain one.
        await coordinator.async_authenticate()
        await coordinator.async_config_entry_first_refresh()
    except UpdateFailed as err:
        await hass.async_add_executor_job(client.close)
        raise ConfigEntryNotReady(str(err)) from err
    except Exception:
        # Setup is retried with a fresh client; do not leak this one.
        await hass.async_add_executor_job(client.close)
        raise

    entry.runtime_data = coordinator
    _async_migrate_account_device(hass, entry)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ElliConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await hass.async_add_executor_job(entry.runtime_data.client.close)

    return unload_ok


class ElliDataUpdateCoordinator(DataUpdateCoordinator[ElliData]):
    """Class to manage fetching Elli data from the API."""

    config_entry: ElliConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        client: ElliAPIClient,
        entry: ElliConfigEntry,
        update_interval: timedelta,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=update_interval,
        )
        self.client = client
        self._entry = entry
        self._unavailable: set[str] = set()

    async def async_authenticate(self) -> None:
        """Exchange the stored refresh token for a usable access token."""
        stored_token = self._entry.data[CONF_REFRESH_TOKEN]
        try:
            tokens = await self._timed("refresh", self.client.refresh, stored_token)
        except ReauthenticationRequired as err:
            raise ConfigEntryAuthFailed("Refresh token is no longer valid") from err
        except Exception as err:
            raise UpdateFailed(f"Could not refresh Elli tokens: {err}") from err

        self.client.set_tokens(tokens)

        # Elli rotates refresh tokens, so persist a new one when it changes.
        if tokens.refresh_token != stored_token:
            self.hass.config_entries.async_update_entry(
                self._entry,
                data={**self._entry.data, CONF_REFRESH_TOKEN: tokens.refresh_token},
            )

    @override
    async def _async_update_data(self) -> ElliData:
        """Fetch data from API endpoint."""
        try:
            return await self._with_auth_retry(self._fetch_data)
        except (ConfigEntryAuthFailed, UpdateFailed):
            raise
        except Exception as err:
            raise UpdateFailed(f"Error communicating with API: {err}") from err

    async def async_download_charging_records(
        self,
        station_id: str,
        rfid_card_id: str,
        created_at_after: str,
        created_at_before: str,
        pdf_timezone: str,
    ) -> bytes:
        """Return the charging records of a station as a PDF."""
        try:
            pdf: bytes = await self._with_auth_retry(
                lambda: self._timed(
                    "get_charging_records_pdf",
                    self.client.get_charging_records_pdf,
                    station_id,
                    rfid_card_id,
                    created_at_after,
                    created_at_before,
                    pdf_timezone,
                )
            )
        except Exception as err:
            raise HomeAssistantError(
                f"Could not download the charging records: {err}"
            ) from err
        return pdf

    async def _with_auth_retry[T](self, call: Callable[[], Awaitable[T]]) -> T:
        """Run API calls, renewing the access token once if it is rejected.

        The one place that decides about a retry: only _is_auth_error() leads
        to a token refresh and a second attempt. Every other failure, and a
        failure of the second attempt, is raised unchanged.
        """
        try:
            return await call()
        except Exception as err:
            if not _is_auth_error(err):
                raise
            _LOGGER.debug("Access token rejected, renewing it: %s", err)

        await self.async_authenticate()
        return await call()

    async def _timed(self, label: str, func: Callable[..., Any], *args: Any) -> Any:
        """Run a blocking client call in the executor and log how long it took."""
        started = monotonic()
        try:
            return await self.hass.async_add_executor_job(func, *args)
        finally:
            _LOGGER.debug("%s took %.1f s", label, monotonic() - started)

    async def _fetch_data(self) -> ElliData:
        """Fetch sessions, stations, RFID cards and accumulated data from the API."""
        sessions = await self._timed(
            "get_charging_sessions", self.client.get_charging_sessions
        )
        stations = await self._timed("get_stations", self.client.get_stations)
        _LOGGER.debug("Stations as parsed from the API: %s", stations)
        await self._merge_firmware_info(stations)

        rfid_cards = await self._fetch_optional(
            "RFID cards", "get_rfid_cards", self.client.get_rfid_cards
        )
        if rfid_cards is None:
            # Keep the cards of the last successful poll, so that their
            # entities stay available through an outage of this endpoint.
            rfid_cards = self.data.rfid_cards if self.data is not None else []

        return ElliData(sessions=sessions, stations=stations, rfid_cards=rfid_cards)

    async def _fetch_optional[T](
        self, what: str, label: str, func: Callable[[], T]
    ) -> T | None:
        """Fetch data the integration can do without; None when that fails.

        Warns once per outage instead of on every poll, which at the default
        five-minute interval would fill the log, and reports the recovery.
        """
        try:
            result: T = await self._timed(label, func)
        except Exception as err:  # noqa: BLE001 - optional data
            if what not in self._unavailable:
                self._unavailable.add(what)
                _LOGGER.warning(
                    "Could not fetch %s, continuing without (further failures "
                    "are logged at debug until it recovers): %s",
                    what,
                    err,
                )
            else:
                _LOGGER.debug("Still could not fetch %s: %s", what, err)
            return None

        if what in self._unavailable:
            self._unavailable.discard(what)
            _LOGGER.info("Fetching %s works again", what)
        return result

    async def _merge_firmware_info(self, stations: list[Station]) -> None:
        """Fetch firmware info and merge it into the station list.

        Enrichment only: /stations already carries firmware_version. The
        firmware endpoint adds the detailed installed_firmware object, and has
        been observed answering 500 FETCH_FIRMWARE_FAILURE for days at a time,
        so a failure here must never cost more than that extra detail.
        """
        firmware_stations = await self._fetch_optional(
            "firmware info", "get_firmware_info", self.client.get_firmware_info
        )
        if firmware_stations is None:
            return

        _LOGGER.debug("Firmware endpoint returned: %s", firmware_stations)
        firmware_map = {
            s.id: s.installed_firmware
            for s in firmware_stations
            if s.installed_firmware
        }
        for station in stations:
            if station.id in firmware_map:
                station.installed_firmware = firmware_map[station.id]
                station.firmware_version = firmware_map[station.id].version


class ElliBaseEntity(CoordinatorEntity[ElliDataUpdateCoordinator]):
    """Shared base for all Elli Charger station entities."""

    has_entity_name = True

    def __init__(self, coordinator: ElliDataUpdateCoordinator, station_id: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._station_id = station_id

    def _get_station(self) -> Station | None:
        """Return the station object for this entity."""
        stations = self.coordinator.data.stations
        return next((s for s in stations if s.id == self._station_id), None)

    def _get_latest_session(self) -> ChargingSession | None:
        """Return the session of this station that started last.

        The API lists active and completed sessions and documents no order.
        """
        return max(
            (
                session
                for session in self.coordinator.data.sessions
                if session.station_id == self._station_id
            ),
            key=_session_start_time,
            default=None,
        )

    @override
    @property
    def available(self) -> bool:
        """Return False if coordinator failed or station is no longer present."""
        return super().available and self._get_station() is not None

    @override
    @property
    def device_info(self) -> DeviceInfo:
        """Group entities under the wallbox device."""
        station = self._get_station()
        name = station.name if station else self._station_id
        model = station.model if station else None
        sw_version = station.firmware_version if station else None
        return DeviceInfo(
            identifiers={(DOMAIN, self._station_id)},
            name=f"Elli Wallbox {name}",
            manufacturer="Elli",
            model=model,
            sw_version=sw_version,
        )
