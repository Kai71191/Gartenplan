"""Gemeinsames für alle Entitäten."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, NAME, SIGNAL_UPDATE
from .manager import Gartenplan


class GartenplanEntity(Entity):
    """Entität, die sich bei jeder Änderung des Plans auffrischt."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, plan: Gartenplan, key: str) -> None:
        """Dem gemeinsamen Gerät zuordnen."""
        self.plan = plan
        self._attr_unique_id = f"{DOMAIN}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, DOMAIN)},
            name=NAME,
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        """Auf Änderungen hören."""
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_UPDATE, self._geaendert)
        )

    @callback
    def _geaendert(self, _plan: Gartenplan) -> None:
        self.async_write_ha_state()
