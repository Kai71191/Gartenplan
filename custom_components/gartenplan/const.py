"""Konstanten und Vorgaben."""

from __future__ import annotations

import logging
from typing import Any, Final

DOMAIN: Final = "gartenplan"
NAME: Final = "Gartenplan"
LOGGER = logging.getLogger(__package__)
PANEL_URL: Final = "gartenplan"
SIGNAL_UPDATE: Final = f"{DOMAIN}_update"
STORAGE_VERSION: Final = 1

CONF_OUTDOOR: Final = "aussensensor"
CONF_WEATHER: Final = "wetter"
CONF_SHELTER: Final = "quartiersensor"
CONF_TARGETS: Final = "ziele"
CONF_TIME: Final = "push_uhrzeit"
CONF_REMIND: Final = "erinnern_tage"
CONF_MAX: Final = "max_pro_tag"
CONF_MINUTES: Final = "max_minuten_werktag"
CONF_REST: Final = "ruhetage"
CONF_HOLIDAYS: Final = "feiertage_frei"
CONF_PREVIEW: Final = "vorschau_tage"
CONF_PANEL: Final = "seitenleiste"
# Eigene und geänderte Einträge, gespeichert in den Optionen
CONF_TASKS: Final = "aufgaben"
CONF_PLANTS: Final = "pflanzen"
CONF_PLANTS_OFF: Final = "pflanzen_aus"
# Nur für den ersten Start
CONF_INDOORS: Final = "start_drinnen"

DEFAULTS: Final[dict[str, Any]] = {
    CONF_OUTDOOR: None,
    CONF_WEATHER: None,
    CONF_SHELTER: None,
    CONF_TARGETS: [],
    CONF_TIME: "08:00:00",
    CONF_REMIND: 3,
    CONF_MAX: 2,
    CONF_MINUTES: 60,
    CONF_REST: ["6"],
    CONF_HOLIDAYS: True,
    CONF_PREVIEW: 0,
    CONF_PANEL: True,
}

ARTEN: Final = (
    "Schnitt",
    "Düngen",
    "Gießen",
    "Winterquartier",
    "Winterschutz",
    "Pflanzenschutz",
    "Umtopfen",
    "Ernte",
    "Pflege",
    "Kontrolle",
    "Vorbereitung",
)

DRAUSSEN: Final = "draussen"
DRINNEN: Final = "drinnen"

# Ab diesem Tageshöchstwert gilt ein Tag als mild genug für Schnitt und Gießen
MILD: Final = 3.0
# So viele Nächte in Folge müssen warm genug sein, bevor Töpfe hinaus dürfen
NAECHTE: Final = 7
# Vorhersagezeitraum für die Frostwarnung in Stunden
VORLAUF: Final = 48
# Tage, die eine versäumte Aufgabe nach ihrem Zeitfenster noch stehen bleibt
NACHLAUF: Final = 14
# Danach meldet sich nachts niemand mehr
PUSH_ENDE: Final = 22

ACTION_PREFIX: Final = "GARTENPLAN"
