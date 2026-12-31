"""Je Topf ein Schalter: im Winterquartier oder draußen."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .entity import GartenplanEntity
from .katalog import Pflanze
from .manager import Gartenplan, GartenplanEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GartenplanEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Schalter anlegen und die entfernter Pflanzen löschen."""
    plan = entry.runtime_data
    schalter = [
        Topf(plan, pflanze) for pflanze in plan.katalog.pflanzen.values() if pflanze.umzug
    ]
    gewollt = {eintrag.unique_id for eintrag in schalter}
    register = er.async_get(hass)
    for eintrag in er.async_entries_for_config_entry(register, entry.entry_id):
        if eintrag.domain == Platform.SWITCH and eintrag.unique_id not in gewollt:
            register.async_remove(eintrag.entity_id)
    async_add_entities(schalter)


class Topf(GartenplanEntity, SwitchEntity):
    """An heißt, der Topf steht im Winterquartier."""

    def __init__(self, plan: Gartenplan, pflanze: Pflanze) -> None:
        """Nach der Pflanze benennen."""
        super().__init__(plan, "topf")
        self._attr_unique_id = f"{DOMAIN}_topf_{pflanze.id}"
        self._attr_translation_placeholders = {"pflanze": pflanze.name}
        self._pflanze = pflanze.id

    @property
    def is_on(self) -> bool:
        """Drinnen."""
        return self._pflanze in self.plan.drinnen

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Steht jetzt drinnen."""
        self.plan.umstellen(self._pflanze, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Steht jetzt draußen."""
        self.plan.umstellen(self._pflanze, False)
