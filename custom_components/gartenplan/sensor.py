"""Zahl der fälligen Aufgaben und die nächste Aufgabe."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import GartenplanEntity
from .manager import GartenplanEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GartenplanEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Sensoren anlegen."""
    plan = entry.runtime_data
    async_add_entities([Faellig(plan, "faellig"), Naechste(plan, "naechste")])


class Faellig(GartenplanEntity, SensorEntity):
    """Wie viele Aufgaben gerade offen sind."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _unrecorded_attributes = frozenset({"aufgaben"})

    @property
    def native_value(self) -> int:
        """Anzahl."""
        return len(self.plan.faellige())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Titel der fälligen Aufgaben."""
        return {"aufgaben": [self.plan.titel(t) for t in self.plan.faellige()]}


class Naechste(GartenplanEntity, SensorEntity):
    """Die nächste geplante Aufgabe nach heute."""

    @property
    def native_value(self) -> str | None:
        """Titel."""
        kommend = self.plan.kommende()
        return self.plan.titel(kommend[0])[:255] if kommend else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Datum dazu."""
        kommend = self.plan.kommende()
        return {"datum": kommend[0].datum.isoformat()} if kommend else {}
