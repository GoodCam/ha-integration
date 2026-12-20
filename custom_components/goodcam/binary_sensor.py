from __future__ import annotations

import asyncio
import logging

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later

from .api import GoodcamAuthError, GoodcamConnectionError
from .const import DOMAIN
from .coordinator import GoodcamExposureEntity, async_add_exposure_entities


logger = logging.getLogger(__name__)

# Seconds without detected motion before the sensor turns off
OFF_DELAY = 5
# Seconds to wait before reconnecting a failed motion stream
RECONNECT_DELAY = 10


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    if entry.runtime_data.features.get("motion_detection"):
        async_add_entities([GoodcamMotionSensor(entry)])

    async_add_exposure_entities(
        entry,
        async_add_entities,
        lambda coordinator: [GoodcamNightModeActiveSensor(coordinator, entry, "night_mode_active")],
    )


class GoodcamMotionSensor(BinarySensorEntity):
    _attr_has_entity_name = True
    _attr_device_class = BinarySensorDeviceClass.MOTION
    _attr_should_poll = False
    _attr_available = False
    _attr_is_on = False

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._client = entry.runtime_data.client
        self._cancel_off = None

        self._attr_unique_id = f"{entry.unique_id}_motion"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.unique_id)})

    async def async_added_to_hass(self) -> None:
        self._entry.async_create_background_task(
            self.hass, self._watch(), f"goodcam motion stream {self.entity_id}"
        )

    async def async_will_remove_from_hass(self) -> None:
        self._cancel_off_timer()

    async def _watch(self) -> None:
        while True:
            try:
                await self._client.watch_motion(self._on_connected, self._on_motion)
            except GoodcamAuthError:
                self._set_disconnected()
                self._entry.async_start_reauth(self.hass)
                return
            except GoodcamConnectionError as err:
                logger.debug("Motion stream of %s disconnected: %s", self.entity_id, err)

            self._set_disconnected()
            await asyncio.sleep(RECONNECT_DELAY)

    @callback
    def _on_connected(self) -> None:
        self._attr_available = True
        self.async_write_ha_state()

    @callback
    def _on_motion(self, motion: bool) -> None:
        if motion:
            self._cancel_off_timer()
            if not self._attr_is_on:
                self._attr_is_on = True
                self.async_write_ha_state()
        elif self._attr_is_on and self._cancel_off is None:
            self._cancel_off = async_call_later(self.hass, OFF_DELAY, self._turn_off)

    @callback
    def _turn_off(self, _now) -> None:
        self._cancel_off = None
        self._attr_is_on = False
        self.async_write_ha_state()

    @callback
    def _set_disconnected(self) -> None:
        self._cancel_off_timer()
        self._attr_available = False
        self._attr_is_on = False
        self.async_write_ha_state()

    @callback
    def _cancel_off_timer(self) -> None:
        if self._cancel_off is not None:
            self._cancel_off()
            self._cancel_off = None


class GoodcamNightModeActiveSensor(GoodcamExposureEntity, BinarySensorEntity):
    @property
    def is_on(self) -> bool | None:
        return self.coordinator.data["info"].get("night_mode")
