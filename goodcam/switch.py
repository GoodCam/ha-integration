from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
    UpdateFailed,
)

from .api import GoodcamAuthError, GoodcamConnectionError
from .const import DOMAIN


logger = logging.getLogger(__name__)

RECORDING_SCAN_INTERVAL = timedelta(minutes=1)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    if not entry.runtime_data.features.get("recording"):
        return

    client = entry.runtime_data.client

    async def _update() -> dict[str, dict]:
        try:
            recordings = await client.get_recordings()
        except GoodcamAuthError as err:
            raise ConfigEntryAuthFailed("Invalid username or password") from err
        except GoodcamConnectionError as err:
            raise UpdateFailed(str(err)) from err
        return {recording["id"]: recording for recording in recordings}

    coordinator = DataUpdateCoordinator(
        hass,
        logger,
        config_entry=entry,
        name=f"{entry.title} recordings",
        update_method=_update,
        update_interval=RECORDING_SCAN_INTERVAL,
    )

    known_recordings: set[str] = set()

    @callback
    def _add_new_recordings() -> None:
        new_recordings = set(coordinator.data or {}) - known_recordings
        known_recordings.update(new_recordings)
        async_add_entities(
            GoodcamRecordingSwitch(coordinator, entry, recording_id)
            for recording_id in sorted(new_recordings)
        )

    entry.async_on_unload(coordinator.async_add_listener(_add_new_recordings))
    await coordinator.async_refresh()
    _add_new_recordings()


class GoodcamRecordingSwitch(CoordinatorEntity[DataUpdateCoordinator[dict[str, dict]]], SwitchEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "recording"

    def __init__(self, coordinator, entry: ConfigEntry, recording_id: str) -> None:
        super().__init__(coordinator)
        self._client = entry.runtime_data.client
        self._recording_id = recording_id

        self._attr_unique_id = f"{entry.unique_id}_recording_{recording_id}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.unique_id)})

    @property
    def _recording(self) -> dict | None:
        return (self.coordinator.data or {}).get(self._recording_id)

    @property
    def available(self) -> bool:
        return super().available and self._recording is not None

    @property
    def is_on(self) -> bool | None:
        recording = self._recording
        return recording.get("enabled") if recording else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set_enabled(False)

    async def _set_enabled(self, enabled: bool) -> None:
        try:
            recording = await self._client.set_recording_enabled(self._recording_id, enabled)
        except GoodcamAuthError as err:
            raise HomeAssistantError("The camera rejected the username or password") from err
        except GoodcamConnectionError as err:
            raise HomeAssistantError(f"Failed to change the recording: {err}") from err

        self.coordinator.async_set_updated_data(
            {**self.coordinator.data, self._recording_id: recording}
        )
