from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfInformation
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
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

STORAGE_SCAN_INTERVAL = timedelta(minutes=5)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    if not entry.runtime_data.features.get("storage"):
        return

    client = entry.runtime_data.client

    async def _update() -> dict[int, dict]:
        try:
            cards = await client.get_sd_cards()
        except GoodcamAuthError as err:
            raise ConfigEntryAuthFailed("Invalid username or password") from err
        except GoodcamConnectionError as err:
            raise UpdateFailed(str(err)) from err
        return {card["id"]: card for card in cards}

    coordinator = DataUpdateCoordinator(
        hass,
        logger,
        config_entry=entry,
        name=f"{entry.title} SD cards",
        update_method=_update,
        update_interval=STORAGE_SCAN_INTERVAL,
    )

    known_cards: set[int] = set()

    @callback
    def _add_new_cards() -> None:
        new_cards = set(coordinator.data or {}) - known_cards
        known_cards.update(new_cards)
        async_add_entities(
            entity
            for card_id in sorted(new_cards)
            for entity in (
                GoodcamSDCardFreeSpaceSensor(coordinator, entry, card_id),
                GoodcamSDCardSizeSensor(coordinator, entry, card_id),
            )
        )

    entry.async_on_unload(coordinator.async_add_listener(_add_new_cards))
    await coordinator.async_refresh()
    _add_new_cards()


class GoodcamSDCardSensor(CoordinatorEntity[DataUpdateCoordinator[dict[int, dict]]], SensorEntity):
    _attr_has_entity_name = True
    _attr_device_class = SensorDeviceClass.DATA_SIZE
    _attr_native_unit_of_measurement = UnitOfInformation.BYTES
    _attr_suggested_unit_of_measurement = UnitOfInformation.GIGABYTES
    _attr_suggested_display_precision = 1

    _key: str

    def __init__(self, coordinator, entry: ConfigEntry, card_id: int) -> None:
        super().__init__(coordinator)
        self._card_id = card_id

        self._attr_translation_key = self._key
        self._attr_unique_id = f"{entry.unique_id}_sd_card_{card_id}_{self._key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.unique_id)})

    @property
    def _card(self) -> dict | None:
        return (self.coordinator.data or {}).get(self._card_id)

    @property
    def available(self) -> bool:
        return super().available and self._card is not None


class GoodcamSDCardFreeSpaceSensor(GoodcamSDCardSensor):
    _key = "sd_card_free_space"
    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> int | None:
        card = self._card
        return card.get("available") if card else None


class GoodcamSDCardSizeSensor(GoodcamSDCardSensor):
    _key = "sd_card_size"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self) -> int | None:
        card = self._card
        return card.get("capacity") if card else None
