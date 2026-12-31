"""Verbindung zwischen Karte und Integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
from typing import Any
from uuid import uuid4

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_connect
import voluptuous as vol

from .const import (
    ARTEN,
    CONF_PLANTS,
    CONF_PLANTS_OFF,
    CONF_SHELTER,
    CONF_TASKS,
    DOMAIN,
    SIGNAL_UPDATE,
)
from .katalog import (
    AUFGABE_FELDER,
    EIGEN,
    PFLANZE_FELDER,
    ist_eigene_aufgabe,
    lade_datei,
)
from .manager import Gartenplan, GartenplanEntry

type Nachricht = dict[str, Any]
type Verbindung = websocket_api.ActiveConnection


def _geloescht(plan: Gartenplan, key: str) -> bool:
    """Von Hand gelöscht, nicht nur ohne Pflanzen."""
    return plan.entry.options.get(CONF_TASKS, {}).get(key, {}).get("aktiv") is False


def daten(plan: Gartenplan) -> Nachricht:
    """Alles, was die Karte zeigt."""
    katalog = plan.katalog
    return {
        "heute": plan.heute.isoformat(),
        "gruppen": katalog.gruppen,
        "arten": ARTEN,
        "pflanzen": {
            key: {
                "name": pflanze.name,
                "info": pflanze.info,
                "gruppe": pflanze.gruppe,
                "topf": pflanze.topf,
                "umzug": pflanze.umzug,
                "ort": (
                    "draussen"
                    if key not in plan.drinnen
                    else "haus"
                    if key in plan.haus
                    else "quartier"
                ),
                "gefahr": key in plan.gefahr,
                "eigen": pflanze.eigen,
                "rein": pflanze.rein,
                "raus": pflanze.raus,
            }
            for key, pflanze in katalog.pflanzen.items()
        },
        "abgewaehlt": {
            key: lade_datei()["pflanzen"][key]["name"]
            for key in plan.entry.options.get(CONF_PLANTS_OFF, ())
            if key in lade_datei()["pflanzen"]
        },
        "aufgaben": {
            key: {
                **asdict(aufgabe),
                "eigen": ist_eigene_aufgabe(key, plan.entry.options),
                "geloescht": _geloescht(plan, key),
            }
            for key, aufgabe in katalog.aufgaben.items()
        },
        "termine": [
            {
                "key": termin.key,
                "aufgabe": termin.aufgabe,
                "titel": plan.titel(termin),
                "wie": plan.wie(termin),
                "pflanzen": (
                    plan.betroffen(aufgabe) or []
                    if (aufgabe := plan.aufgabe(termin))
                    else []
                ),
                "datum": termin.datum.isoformat(),
                "status": termin.status,
                "am": termin.am.isoformat() if termin.am else None,
                "faellig": plan.faellig(termin),
                "wartet": plan.wartet(termin),
                "eilig": plan.eilig(termin),
                "ausgeloest": termin.ausgeloest,
                "grund": termin.grund,
            }
            for termin in sorted(
                plan.termine.values(), key=lambda t: (not plan.eilig(t), t.datum, t.key)
            )
        ],
        "temperatur": {
            "aussen": plan.aussen,
            "tief": plan.tief,
            "hoch": plan.hoch,
            "quartier": plan.quartier,
            "quartiersensor": bool(plan.optionen[CONF_SHELTER]),
        },
    }


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe"})
@callback
def ws_subscribe(hass: HomeAssistant, connection: Verbindung, msg: Nachricht) -> None:
    """Den Plan liefern und bei jeder Änderung erneut senden."""
    if not (entries := hass.config_entries.async_loaded_entries(DOMAIN)):
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "Integration ist nicht geladen"
        )
        return

    @callback
    def senden(plan: Gartenplan) -> None:
        connection.send_message(websocket_api.event_message(msg["id"], daten(plan)))

    # Über den Dispatcher, damit die Karte auch ein Neuladen übersteht
    connection.subscriptions[msg["id"]] = async_dispatcher_connect(
        hass, SIGNAL_UPDATE, senden
    )
    connection.send_result(msg["id"])
    senden(entries[0].runtime_data)


def _mit_plan(
    hass: HomeAssistant,
    connection: Verbindung,
    msg: Nachricht,
    aktion: Callable[[GartenplanEntry], Any],
) -> None:
    """Aktion ausführen und Fehler verständlich zurückgeben."""
    if not (entries := hass.config_entries.async_loaded_entries(DOMAIN)):
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "Integration ist nicht geladen"
        )
        return
    try:
        ergebnis = aktion(entries[0])
    except (ServiceValidationError, vol.Invalid) as err:
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, str(err))
        return
    connection.send_result(msg["id"], ergebnis)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/termin",
        vol.Required("key"): str,
        vol.Required("aktion"): vol.In(
            ("erledigt", "zurueck", "auslassen", "verschieben")
        ),
        vol.Optional("datum"): cv.date,
    }
)
@callback
def ws_termin(hass: HomeAssistant, connection: Verbindung, msg: Nachricht) -> None:
    """Abhaken, zurücknehmen, auslassen oder verschieben."""

    def aktion(entry: GartenplanEntry) -> None:
        plan, key = entry.runtime_data, msg["key"]
        if msg["aktion"] == "erledigt":
            plan.erledigen(key)
        elif msg["aktion"] == "zurueck":
            plan.zuruecknehmen(key)
        elif msg["aktion"] == "auslassen":
            plan.auslassen(key)
        elif "datum" in msg:
            plan.verschieben(key, msg["datum"])
        else:
            raise ServiceValidationError("Datum fehlt.")

    _mit_plan(hass, connection, msg, aktion)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/notiz",
        vol.Optional("key"): str,
        vol.Required("titel"): vol.All(str, vol.Strip, vol.Length(min=1, max=120)),
        vol.Optional("datum"): cv.date,
        vol.Optional("wie", default=""): str,
    }
)
@callback
def ws_notiz(hass: HomeAssistant, connection: Verbindung, msg: Nachricht) -> None:
    """Einmaligen eigenen Eintrag anlegen oder ändern."""

    def aktion(entry: GartenplanEntry) -> Nachricht:
        plan, key = entry.runtime_data, msg.get("key")
        if key is None:
            return {"key": plan.anlegen(msg["titel"], msg.get("datum"), msg["wie"]).key}
        plan.aendern(key, msg["titel"], msg["wie"])
        if "datum" in msg and msg["datum"] != plan.termine[key].datum:
            plan.verschieben(key, msg["datum"])
        return {"key": key}

    _mit_plan(hass, connection, msg, aktion)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/umstellen",
        vol.Required("pflanze"): str,
        vol.Required("ort"): vol.In(("draussen", "quartier", "haus")),
    }
)
@callback
def ws_umstellen(hass: HomeAssistant, connection: Verbindung, msg: Nachricht) -> None:
    """Festhalten, wo ein Topf steht."""
    ort = msg["ort"]
    _mit_plan(
        hass,
        connection,
        msg,
        lambda entry: entry.runtime_data.umstellen(
            msg["pflanze"],
            ort != "draussen",
            None if ort == "draussen" else ort == "haus",
        ),
    )


def _optionen(hass: HomeAssistant, entry: GartenplanEntry, neu: Nachricht) -> None:
    """Optionen speichern, danach lädt sich die Integration neu."""
    hass.config_entries.async_update_entry(entry, options={**entry.options, **neu})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/aufgabe",
        vol.Optional("aufgabe"): str,
        vol.Required("felder"): dict,
    }
)
@websocket_api.require_admin
@callback
def ws_aufgabe(hass: HomeAssistant, connection: Verbindung, msg: Nachricht) -> None:
    """Aufgabe ändern oder neu anlegen."""

    def aktion(entry: GartenplanEntry) -> Nachricht:
        katalog = entry.runtime_data.katalog
        felder = AUFGABE_FELDER(msg["felder"])
        key = msg.get("aufgabe")
        if key is None:
            fehlt = [n for n in ("titel", "gruppe", "von", "bis") if not felder.get(n)]
            if fehlt:
                raise ServiceValidationError(f"Es fehlt: {', '.join(fehlt)}")
            key = f"{EIGEN}{uuid4().hex[:12]}"
        elif key not in katalog.aufgaben:
            raise ServiceValidationError("Diese Aufgabe gibt es nicht.")
        if "gruppe" in felder and felder["gruppe"] not in katalog.gruppen:
            raise ServiceValidationError("Diese Gruppe gibt es nicht.")
        felder["pflanzen"] = [
            pflanze
            for pflanze in felder.get(
                "pflanzen",
                katalog.aufgaben[key].pflanzen if key in katalog.aufgaben else (),
            )
            if pflanze in katalog.pflanzen
        ]
        if felder.get("nur_ausloeser") and not felder.get(
            "ausloeser",
            katalog.aufgaben[key].ausloeser if key in katalog.aufgaben else None,
        ):
            felder["nur_ausloeser"] = False
        aufgaben = dict(entry.options.get(CONF_TASKS, {}))
        aufgaben[key] = {**aufgaben.get(key, {}), **felder}
        _optionen(hass, entry, {CONF_TASKS: aufgaben})
        return {"id": key}

    _mit_plan(hass, connection, msg, aktion)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/aufgabe_weg",
        vol.Required("aufgabe"): str,
        vol.Optional("art", default="loeschen"): vol.In(
            ("loeschen", "zurueckholen", "original")
        ),
    }
)
@websocket_api.require_admin
@callback
def ws_aufgabe_weg(hass: HomeAssistant, connection: Verbindung, msg: Nachricht) -> None:
    """Aufgabe löschen, zurückholen oder auf den mitgelieferten Stand setzen.

    Mitgelieferte Aufgaben werden nur ausgeblendet, sonst kämen sie mit dem
    nächsten Update zurück.
    """

    def aktion(entry: GartenplanEntry) -> None:
        key = msg["aufgabe"]
        if key not in entry.runtime_data.katalog.aufgaben:
            raise ServiceValidationError("Diese Aufgabe gibt es nicht.")
        aufgaben = dict(entry.options.get(CONF_TASKS, {}))
        geaendert = dict(aufgaben.pop(key, {}))
        if msg["art"] == "loeschen" and not ist_eigene_aufgabe(key, entry.options):
            aufgaben[key] = {**geaendert, "aktiv": False}
        elif msg["art"] == "zurueckholen":
            geaendert.pop("aktiv", None)
            if geaendert:
                aufgaben[key] = geaendert
        elif msg["art"] == "original" and ist_eigene_aufgabe(key, entry.options):
            raise ServiceValidationError("Eigene Aufgaben haben kein Original.")
        _optionen(hass, entry, {CONF_TASKS: aufgaben})

    _mit_plan(hass, connection, msg, aktion)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/pflanze",
        vol.Optional("pflanze"): str,
        vol.Required("felder"): dict,
    }
)
@websocket_api.require_admin
@callback
def ws_pflanze(hass: HomeAssistant, connection: Verbindung, msg: Nachricht) -> None:
    """Eigene Pflanze anlegen oder ändern."""

    def aktion(entry: GartenplanEntry) -> Nachricht:
        felder = PFLANZE_FELDER(msg["felder"])
        if felder["gruppe"] not in entry.runtime_data.katalog.gruppen:
            raise ServiceValidationError("Diese Gruppe gibt es nicht.")
        pflanzen = dict(entry.options.get(CONF_PLANTS, {}))
        key = msg.get("pflanze") or f"{EIGEN}{uuid4().hex[:12]}"
        if msg.get("pflanze") and key not in pflanzen:
            raise ServiceValidationError("Nur eigene Pflanzen lassen sich ändern.")
        pflanzen[key] = felder
        _optionen(hass, entry, {CONF_PLANTS: pflanzen})
        return {"id": key}

    _mit_plan(hass, connection, msg, aktion)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/pflanze_weg",
        vol.Required("pflanze"): str,
        vol.Optional("zurueck", default=False): bool,
    }
)
@websocket_api.require_admin
@callback
def ws_pflanze_weg(hass: HomeAssistant, connection: Verbindung, msg: Nachricht) -> None:
    """Pflanze entfernen oder eine mitgelieferte zurückholen."""

    def aktion(entry: GartenplanEntry) -> None:
        key = msg["pflanze"]
        pflanzen = dict(entry.options.get(CONF_PLANTS, {}))
        aus = [item for item in entry.options.get(CONF_PLANTS_OFF, ()) if item != key]
        if pflanzen.pop(key, None) is None and not msg["zurueck"]:
            if key not in lade_datei()["pflanzen"]:
                raise ServiceValidationError("Diese Pflanze gibt es nicht.")
            aus.append(key)
        _optionen(hass, entry, {CONF_PLANTS: pflanzen, CONF_PLANTS_OFF: aus})

    _mit_plan(hass, connection, msg, aktion)


BEFEHLE = (
    ws_subscribe,
    ws_termin,
    ws_notiz,
    ws_umstellen,
    ws_aufgabe,
    ws_aufgabe_weg,
    ws_pflanze,
    ws_pflanze_weg,
)
