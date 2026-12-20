from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import (
    GoodcamExposureCoordinator,
    GoodcamExposureEntity,
    async_add_exposure_entities,
)

NIGHT_MODES = ["auto", "on", "off"]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_exposure_entities(
        entry,
        async_add_entities,
        lambda coordinator: [GoodcamNightModeSelect(coordinator, entry, "night_mode")],
    )


class GoodcamNightModeSelect(GoodcamExposureEntity, SelectEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = NIGHT_MODES

    @property
    def current_option(self) -> str | None:
        mode = self.coordinator.data["settings"].get("night_mode")
        return mode if mode in NIGHT_MODES else None

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_update_settings({"night_mode": option})
