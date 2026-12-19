from __future__ import annotations

from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo

from .const import DOMAIN


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([GoodcamRtspCamera(entry)])


class GoodcamRtspCamera(Camera):
    _attr_has_entity_name = True
    _attr_name = "Camera"
    _attr_supported_features = CameraEntityFeature.STREAM

    def __init__(self, entry: ConfigEntry) -> None:
        super().__init__()
        self._entry = entry

        data = entry.runtime_data
        self._rtsp_url = data.rtsp_url

        self._attr_unique_id = f"{entry.unique_id}_camera"

        # ✅ This makes it show under Settings → Devices
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            connections={(CONNECTION_NETWORK_MAC, entry.unique_id)},
            name=entry.title,
            manufacturer="Goodcam",
            model="Goodcam",
            sw_version=data.firmware.get("version"),
            hw_version=data.firmware.get("board"),
        )

    async def stream_source(self) -> str | None:
        return self._rtsp_url

    @property
    def use_stream_for_stills(self) -> bool:
        return True
