from __future__ import annotations

import logging
from datetime import timedelta

from collections.abc import Callable, Iterable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
    UpdateFailed,
)

from .api import GoodcamApiClient, GoodcamAuthError, GoodcamConnectionError
from .const import DOMAIN


logger = logging.getLogger(__name__)

RECORDING_SCAN_INTERVAL = timedelta(minutes=1)
EXPOSURE_SCAN_INTERVAL = timedelta(minutes=1)


class GoodcamRecordingsCoordinator(DataUpdateCoordinator[dict[str, dict]]):
    """Polls the camera's recordings, keyed by recording ID."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: GoodcamApiClient) -> None:
        super().__init__(
            hass,
            logger,
            config_entry=entry,
            name=f"{entry.title} recordings",
            update_interval=RECORDING_SCAN_INTERVAL,
        )
        self.client = client

    async def _async_update_data(self) -> dict[str, dict]:
        try:
            recordings = await self.client.get_recordings()
        except GoodcamAuthError as err:
            raise ConfigEntryAuthFailed("Invalid username or password") from err
        except GoodcamConnectionError as err:
            raise UpdateFailed(str(err)) from err
        return {recording["id"]: recording for recording in recordings}


class GoodcamExposureCoordinator(DataUpdateCoordinator[dict[str, dict]]):
    """Polls the night mode state and the exposure settings."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: GoodcamApiClient) -> None:
        super().__init__(
            hass,
            logger,
            config_entry=entry,
            name=f"{entry.title} exposure",
            update_interval=EXPOSURE_SCAN_INTERVAL,
        )
        self.client = client

    async def _async_update_data(self) -> dict[str, dict]:
        try:
            return {
                "info": await self.client.get_exposure_info(),
                "settings": await self.client.get_exposure_settings(),
            }
        except GoodcamAuthError as err:
            raise ConfigEntryAuthFailed("Invalid username or password") from err
        except GoodcamConnectionError as err:
            raise UpdateFailed(str(err)) from err

    async def async_update_settings(self, settings: dict) -> None:
        try:
            updated = await self.client.update_exposure_settings(settings)
        except GoodcamAuthError as err:
            raise HomeAssistantError("The camera rejected the username or password") from err
        except GoodcamConnectionError as err:
            raise HomeAssistantError(f"Failed to change the camera settings: {err}") from err

        self.async_set_updated_data({**self.data, "settings": updated})
        await self.async_request_refresh()


class GoodcamExposureEntity(CoordinatorEntity[GoodcamExposureCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: GoodcamExposureCoordinator, entry: ConfigEntry, key: str) -> None:
        super().__init__(coordinator)
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.unique_id}_{key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.unique_id)})


@callback
def async_add_exposure_entities(
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
    create_entities: Callable[[GoodcamExposureCoordinator], Iterable[Entity]],
) -> None:
    """Add the entities once the camera has returned its exposure data."""
    coordinator = entry.runtime_data.exposure
    added = False

    @callback
    def _add() -> None:
        nonlocal added
        if not added and coordinator.data is not None:
            added = True
            async_add_entities(create_entities(coordinator))

    entry.async_on_unload(coordinator.async_add_listener(_add))
    _add()
