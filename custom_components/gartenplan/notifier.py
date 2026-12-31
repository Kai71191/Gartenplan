"""Benachrichtigungen verschicken und auf ihre Knöpfe reagieren."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
import voluptuous as vol

from .const import ACTION_PREFIX, DOMAIN, LOGGER, PANEL_URL

PREFIX_ENTITY = "entity:"
PREFIX_SERVICE = "service:"
EINZELN = 3

KNOEPFE = (("ERLEDIGT", "Erledigt"), ("MORGEN", "Morgen"), ("SPAETER", "In 3 Tagen"))


@dataclass(slots=True)
class Meldung:
    """Eine Aufgabe als Nachricht."""

    key: str
    titel: str
    text: str
    eilig: bool = False


def available_targets(hass: HomeAssistant) -> list[tuple[str, str]]:
    """Auswählbare Ziele als Paare aus Wert und Beschriftung."""
    services = sorted(
        name
        for name in hass.services.async_services_for_domain("notify")
        if name not in ("send_message", "persistent_notification")
    )
    targets = [(f"{PREFIX_SERVICE}{name}", f"notify.{name}") for name in services]
    return targets + sorted(
        (f"{PREFIX_ENTITY}{state.entity_id}", f"{state.name} (Entität)")
        for state in hass.states.async_all("notify")
    )


def _tag(key: str) -> str:
    return f"{DOMAIN}-{key}"


def _nutzlast(meldung: Meldung, knoepfe: bool) -> dict[str, Any]:
    """Zusatzdaten für die Home-Assistant-App auf iPhone und Android."""
    daten: dict[str, Any] = {
        "tag": _tag(meldung.key),
        "group": DOMAIN,
        "url": f"/{PANEL_URL}",
        "clickAction": f"/{PANEL_URL}",
    }
    if knoepfe:
        daten["actions"] = [
            {"action": f"{ACTION_PREFIX}_{art}|{meldung.key}", "title": text}
            for art, text in KNOEPFE
        ]
    if meldung.eilig:
        daten |= {
            "ttl": 0,
            "priority": "high",
            "push": {"interruption-level": "time-sensitive"},
        }
    return daten


async def _async_sende(hass: HomeAssistant, target: str, daten: dict[str, Any]) -> bool:
    if target.startswith(PREFIX_ENTITY):
        service = "send_message"
        daten = {k: v for k, v in daten.items() if k != "data"}
        daten[ATTR_ENTITY_ID] = target.removeprefix(PREFIX_ENTITY)
    else:
        service = target.removeprefix(PREFIX_SERVICE)
    try:
        await hass.services.async_call("notify", service, daten, blocking=True)
    except (HomeAssistantError, vol.Invalid, TimeoutError) as err:
        LOGGER.warning("Benachrichtigung an %s fehlgeschlagen: %s", target, err)
        return False
    return True


async def async_melde(
    hass: HomeAssistant, targets: list[str], meldungen: list[Meldung]
) -> None:
    """Je Aufgabe eine Nachricht, bei vielen eine gemeinsame."""
    knoepfe = len(meldungen) <= EINZELN
    if not knoepfe:
        titel = "\n".join(f"• {meldung.titel}" for meldung in meldungen)
        meldungen = [
            Meldung(
                "sammel",
                f"{len(meldungen)} Aufgaben im Garten",
                titel,
                any(meldung.eilig for meldung in meldungen),
            )
        ]
    for meldung in meldungen:
        daten = {
            "title": meldung.titel,
            "message": meldung.text or meldung.titel,
            "data": _nutzlast(meldung, knoepfe),
        }
        # Nacheinander, damit die Reihenfolge auf dem Handy stimmt
        erreicht = [await _async_sende(hass, target, daten) for target in targets]
        if not any(erreicht):
            persistent_notification.async_create(
                hass, daten["message"], meldung.titel, _tag(meldung.key)
            )


async def async_raeume_auf(hass: HomeAssistant, targets: list[str], key: str) -> None:
    """Erledigtes vom Handy verschwinden lassen."""
    persistent_notification.async_dismiss(hass, _tag(key))
    for target in targets:
        if target.startswith(f"{PREFIX_SERVICE}mobile_app_"):
            await _async_sende(
                hass,
                target,
                {"message": "clear_notification", "data": {"tag": _tag(key)}},
            )
