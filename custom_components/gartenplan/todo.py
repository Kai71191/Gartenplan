"""Fällige Aufgaben als To-do-Liste."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
    TodoListEntity,
    TodoListEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_PREVIEW
from .entity import GartenplanEntity
from .manager import GartenplanEntry
from .termine import ERLEDIGT, Termin

# So lange bleibt Erledigtes sichtbar und lässt sich zurücknehmen
SICHTBAR = timedelta(days=2)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GartenplanEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Liste anlegen."""
    async_add_entities([GartenListe(entry.runtime_data, "aufgaben")])


def _tag(wert: date | datetime | None) -> date | None:
    return wert.date() if isinstance(wert, datetime) else wert


class GartenListe(GartenplanEntity, TodoListEntity):
    """Zeigt, was dran ist, und nimmt eigene Einträge an."""

    _attr_supported_features = (
        TodoListEntityFeature.CREATE_TODO_ITEM
        | TodoListEntityFeature.UPDATE_TODO_ITEM
        | TodoListEntityFeature.DELETE_TODO_ITEM
        | TodoListEntityFeature.SET_DUE_DATE_ON_ITEM
        | TodoListEntityFeature.SET_DESCRIPTION_ON_ITEM
    )

    @property
    def todo_items(self) -> list[TodoItem]:
        """Fälliges, auf Wunsch eine Vorschau und kürzlich Erledigtes."""
        plan = self.plan
        fertig = [
            termin
            for termin in plan.termine.values()
            if termin.status == ERLEDIGT
            and termin.am
            and plan.heute - termin.am <= SICHTBAR
        ]
        offen = plan.faellige() + plan.kommende(int(plan.optionen[CONF_PREVIEW]))
        return [self._eintrag(termin) for termin in (*offen, *fertig)]

    def _eintrag(self, termin: Termin) -> TodoItem:
        return TodoItem(
            uid=termin.key,
            summary=self.plan.titel(termin),
            status=(
                TodoItemStatus.NEEDS_ACTION if termin.offen else TodoItemStatus.COMPLETED
            ),
            due=termin.datum,
            description=self.plan.beschreibung(termin) or None,
        )

    async def async_create_todo_item(self, item: TodoItem) -> None:
        """Eigenen einmaligen Eintrag anlegen."""
        self.plan.anlegen(item.summary or "", _tag(item.due), item.description or "")

    async def async_update_todo_item(self, item: TodoItem) -> None:
        """Abhaken, zurücknehmen, verschieben oder umbenennen."""
        plan = self.plan
        key = item.uid or ""
        termin = plan.termine.get(key)
        if termin and not termin.aufgabe:
            plan.aendern(key, item.summary or termin.titel, item.description or "")
        if termin and termin.offen and (neu := _tag(item.due)) and neu != termin.datum:
            plan.verschieben(key, neu)
        if item.status == TodoItemStatus.COMPLETED:
            plan.erledigen(key)
        elif item.status == TodoItemStatus.NEEDS_ACTION:
            plan.zuruecknehmen(key)

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        """Eigene Einträge löschen, geplante dieses Mal auslassen."""
        for uid in uids:
            self.plan.auslassen(uid)
