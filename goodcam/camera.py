from __future__ import annotations
import logging

from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN, CONF_RTSP_URL, CONF_IP


logger = logging.getLogger(__name__)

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

        self._rtsp_url = entry.data.get(CONF_RTSP_URL)
        self._ip = entry.data.get(CONF_IP)

        self._attr_unique_id = f"{entry.unique_id}_camera"

        # ✅ This makes it show under Settings → Devices
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            name=entry.title,
            manufacturer="Goodcam",
            model="Goodcam",
            configuration_url=f"http://{self._ip}",
        )

    async def stream_source(self) -> str | None:
        logger.info("stream_source requested for %s -> %s", self._ip, self._rtsp_url)
        return self._rtsp_url

    async def async_camera_image(self, width=None, height=None):
        """Return a still image from the camera."""
        try:
            image = await async_get_image_from_stream(self.hass, self.entity_id)
            return image.content
        except Exception:
            return None

    @property
    def extra_state_attributes(self) -> dict:
        # TODO: Security issue, remove before public version
        return {
            "goodcam_stream_source": self._rtsp_url,
        }
