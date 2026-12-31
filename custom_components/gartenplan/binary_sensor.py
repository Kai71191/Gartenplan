"""Warnung, wenn es im Winterquartier zu kalt wird."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_SHELTER
from .entity import GartenplanEntity
from .manager import GartenplanEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GartenplanEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Nur mit einem Sensor im Winterquartier sinnvoll."""
    plan = entry.runtime_data
    if plan.optionen[CONF_SHELTER]:
        async_add_entities([QuartierKalt(plan, "quartier_kalt")])


class QuartierKalt(GartenplanEntity, BinarySensorEntity):
    """An, sobald es für einen der eingeräumten Töpfe zu kalt ist."""

    _attr_device_class = BinarySensorDeviceClass.COLD

    @property
    def available(self) -> bool:
        """Ohne Messwert keine Aussage."""
        return self.plan.quartier is not None

    @property
    def is_on(self) -> bool:
        """Mindestens eine Pflanze in Gefahr."""
        return bool(self.plan.gefahr)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Welche Pflanzen betroffen sind."""
        pflanzen = self.plan.katalog.pflanzen
        return {"pflanzen": sorted(pflanzen[key].name for key in self.plan.gefahr)}
