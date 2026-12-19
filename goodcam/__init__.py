from __future__ import annotations

from dataclasses import dataclass

from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady

from .api import GoodcamApiClient, GoodcamAuthError, GoodcamConnectionError
from .const import CONF_IP, CONF_PASSWORD, CONF_PORT, CONF_ROOT, CONF_USERNAME


@dataclass
class GoodcamData:
    rtsp_url: str
    firmware: dict


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    client = GoodcamApiClient(
        hass=hass,
        ip=entry.data[CONF_IP],
        port=entry.data[CONF_PORT],
        root=entry.data[CONF_ROOT],
        username=entry.data[CONF_USERNAME],
        password=entry.data[CONF_PASSWORD],
    )

    try:
        entry.runtime_data = GoodcamData(
            rtsp_url=await client.get_rtsp_url(),
            firmware=await client.get_firmware_info(),
        )
    except GoodcamAuthError as err:
        raise ConfigEntryAuthFailed("Invalid username or password") from err
    except GoodcamConnectionError as err:
        raise ConfigEntryNotReady(str(err)) from err

    await hass.config_entries.async_forward_entry_setups(entry, ["camera"])
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, ["camera"])
