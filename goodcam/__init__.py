from __future__ import annotations

from dataclasses import dataclass

from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady

from .api import GoodcamApiClient, GoodcamAuthError, GoodcamConnectionError
from .const import CONF_IP, CONF_PASSWORD, CONF_PORT, CONF_ROOT, CONF_USERNAME


PLATFORMS = ["camera", "binary_sensor", "sensor", "switch"]


@dataclass
class GoodcamData:
    client: GoodcamApiClient
    rtsp_url: str
    firmware: dict
    features: dict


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
        rtsp_url = await client.get_rtsp_url()
        info = await client.get_basic_info()
    except GoodcamAuthError as err:
        raise ConfigEntryAuthFailed("Invalid username or password") from err
    except GoodcamConnectionError as err:
        raise ConfigEntryNotReady(str(err)) from err

    entry.runtime_data = GoodcamData(
        client=client,
        rtsp_url=rtsp_url,
        firmware=info.get("firmware") or {},
        features=info.get("features") or {},
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
