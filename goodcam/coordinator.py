from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import GoodcamApiClient, GoodcamAuthError, GoodcamConnectionError


logger = logging.getLogger(__name__)

RECORDING_SCAN_INTERVAL = timedelta(minutes=1)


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
