from __future__ import annotations

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import GoodcamAuthError, GoodcamConnectionError, GoodcamNotSupportedError
from .const import DOMAIN


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([GoodcamRebootButton(entry)])


class GoodcamRebootButton(ButtonEntity):
    _attr_has_entity_name = True
    _attr_device_class = ButtonDeviceClass.RESTART
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, entry: ConfigEntry) -> None:
        self._client = entry.runtime_data.client

        self._attr_unique_id = f"{entry.unique_id}_reboot"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.unique_id)})

    async def async_press(self) -> None:
        try:
            await self._client.reboot()
        except GoodcamNotSupportedError as err:
            raise HomeAssistantError("Restarting is disabled on this camera") from err
        except GoodcamAuthError as err:
            raise HomeAssistantError("The camera rejected the username or password") from err
        except GoodcamConnectionError as err:
            raise HomeAssistantError(f"Failed to restart the camera: {err}") from err
