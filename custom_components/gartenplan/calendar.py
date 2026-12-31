"""Alle geplanten Termine als Kalender."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .entity import GartenplanEntity
from .manager import GartenplanEntry
from .termine import Termin


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GartenplanEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Kalender anlegen."""
    async_add_entities([GartenKalender(entry.runtime_data, "kalender")])


class GartenKalender(GartenplanEntity, CalendarEntity):
    """Offene Termine der nächsten zwölf Monate."""

    @property
    def event(self) -> CalendarEvent | None:
        """Was als Nächstes ansteht."""
        offen = [
            termin
            for termin in self.plan.termine.values()
            if termin.offen and termin.datum >= self.plan.heute
        ]
        if not offen:
            return None
        return self._ereignis(min(offen, key=lambda t: (t.datum, t.key)))

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        """Termine im gewünschten Zeitraum."""
        ab, bis = dt_util.as_local(start_date).date(), dt_util.as_local(end_date).date()
        return [
            self._ereignis(termin)
            for termin in sorted(self.plan.termine.values(), key=lambda t: t.datum)
            if termin.offen and ab <= termin.datum <= bis
        ]

    def _ereignis(self, termin: Termin) -> CalendarEvent:
        aufgabe = self.plan.aufgabe(termin)
        titel = self.plan.titel(termin)
        if aufgabe and aufgabe.ausloeser and not termin.ausgeloest:
            titel = f"Spätestens: {titel}"
        return CalendarEvent(
            start=termin.datum,
            end=termin.datum + timedelta(days=1),
            summary=titel,
            description=self.plan.beschreibung(termin) or None,
            uid=termin.key,
        )
