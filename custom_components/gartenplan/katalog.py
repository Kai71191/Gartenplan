"""Pflanzen und Aufgaben: mitgeliefert, geändert und selbst angelegt."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields
from functools import cache
from pathlib import Path
import re
from typing import Any

from homeassistant.util.yaml import load_yaml_dict
import voluptuous as vol

from .const import ARTEN, CONF_PLANTS, CONF_PLANTS_OFF, CONF_TASKS, DRAUSSEN, DRINNEN

EIGEN = "eigen_"
UMZUEGE = ("rein", "raus")


def _mmtt(value: Any) -> str:
    """Tag ohne Jahr, zum Beispiel „03-15“."""
    text = str(value)
    if not re.fullmatch(r"(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])", text):
        raise vol.Invalid("Tag muss die Form MM-TT haben")
    monat, tag = (int(teil) for teil in text.split("-"))
    if tag > (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)[monat - 1]:
        raise vol.Invalid("Diesen Tag gibt es nicht")
    return text


_GRAD = vol.All(vol.Coerce(float), vol.Range(-40, 50))
AUSLOESER = vol.Any(
    None,
    *(
        {vol.Required(art): _GRAD}
        for art in (
            "nacht_unter",
            "naechte_ueber",
            "tag_ueber",
            "quartier_unter",
            "quartier_ueber",
        )
    ),
)
_TEXT = vol.All(str, vol.Strip, vol.Length(min=1, max=120))

# Was sich an einer Aufgabe ändern lässt
AUFGABE_FELDER = vol.Schema(
    {
        vol.Optional("titel"): _TEXT,
        vol.Optional("gruppe"): str,
        vol.Optional("art"): vol.In(ARTEN),
        vol.Optional("pflanzen"): [str],
        vol.Optional("von"): _mmtt,
        vol.Optional("bis"): _mmtt,
        vol.Optional("dauer"): vol.All(vol.Coerce(int), vol.Range(5, 600)),
        vol.Optional("wie"): vol.All(str, vol.Strip, vol.Length(max=2000)),
        vol.Optional("alle_tage"): vol.All(vol.Coerce(int), vol.Range(0, 366)),
        vol.Optional("frostfrei"): bool,
        vol.Optional("ausloeser"): AUSLOESER,
        vol.Optional("nur_ausloeser"): bool,
        vol.Optional("aktiv"): bool,
    }
)
PFLANZE_FELDER = vol.Schema(
    {
        vol.Required("name"): _TEXT,
        vol.Optional("info", default=""): vol.All(str, vol.Strip, vol.Length(max=500)),
        vol.Required("gruppe"): str,
        vol.Optional("topf", default=False): bool,
        # Nur für Töpfe, die im Winter umziehen
        vol.Optional("rein"): vol.Any(None, _GRAD),
        vol.Optional("raus"): vol.Any(None, _GRAD),
    }
)


@dataclass(slots=True)
class Pflanze:
    """Eine Pflanze mit kurzer Erklärung."""

    id: str
    name: str
    gruppe: str
    info: str = ""
    topf: bool = False
    umzug: bool = False
    quartier_min: float | None = None
    # Überwintert besser im Haus als im unbeheizten Quartier
    haus: bool = False
    rein: float | None = None
    raus: float | None = None

    @property
    def eigen(self) -> bool:
        """Selbst angelegt."""
        return self.id.startswith(EIGEN)


@dataclass(slots=True)
class Aufgabe:
    """Eine Aufgabe mit Zeitfenster, Wiederholung oder Temperaturauslöser."""

    id: str
    titel: str
    gruppe: str
    von: str
    bis: str
    art: str = "Pflege"
    pflanzen: tuple[str, ...] = ()
    dauer: int = 20
    wie: str = ""
    alle_tage: int = 0
    frostfrei: bool = False
    ausloeser: dict[str, float] | None = None
    nur_ausloeser: bool = False
    gilt: int = 1
    pause: int = 1
    nach: dict[str, Any] | None = None
    ort: str | None = None
    setzt: str | None = None
    aktiv: bool = True
    geaendert: bool = False

    @property
    def signatur(self) -> str:
        """Ändert sich, sobald die Aufgabe neu eingeplant werden muss."""
        ausloeser = sorted((self.ausloeser or {}).items())
        return (
            f"{self.von}|{self.bis}|{self.alle_tage}|{self.dauer}|{ausloeser}"
            f"|{self.nur_ausloeser}|{self.aktiv}"
        )


@dataclass(slots=True)
class Katalog:
    """Alles, was gepflegt wird."""

    gruppen: dict[str, str]
    pflanzen: dict[str, Pflanze]
    aufgaben: dict[str, Aufgabe]


def ist_eigene_aufgabe(key: str, optionen: Mapping[str, Any]) -> bool:
    """Selbst angelegt, im Unterschied zu mitgelieferten und den Umzügen eigener Töpfe."""
    umzuege = {f"{p}_{art}" for p in optionen.get(CONF_PLANTS, {}) for art in UMZUEGE}
    return key.startswith(EIGEN) and key not in umzuege


_AUFGABE_NAMEN = {feld.name for feld in fields(Aufgabe)}
_PFLANZE_NAMEN = {feld.name for feld in fields(Pflanze)}


@cache
def lade_datei() -> dict[str, Any]:
    """Mitgelieferte Daten einmal einlesen, blockiert."""
    return load_yaml_dict(str(Path(__file__).parent / "katalog.yaml"))


def _aufgabe(daten: Mapping[str, Any], **mehr: Any) -> Aufgabe:
    werte = {name: wert for name, wert in daten.items() if name in _AUFGABE_NAMEN}
    if bedingung := daten.get("bedingung"):
        werte.setdefault("frostfrei", bool(bedingung.get("frostfrei")))
    werte["pflanzen"] = tuple(werte.get("pflanzen") or ())
    # Im Katalog steht der einfache Strich, weil „: “ in YAML eine Bedeutung hat
    for name in ("titel", "wie"):
        werte[name] = str(werte.get(name, "")).replace(" - ", " – ")
    return Aufgabe(**{**werte, **mehr})


def _umzuege(pflanze: Pflanze) -> list[Aufgabe]:
    """Aufgaben für einen selbst angelegten Topf, der im Winter umzieht."""
    aufgaben: list[Aufgabe] = []
    gemeinsam: dict[str, Any] = {
        "gruppe": pflanze.gruppe,
        "art": "Winterquartier",
        "pflanzen": (pflanze.id,),
    }
    if pflanze.rein is not None:
        aufgaben.append(
            Aufgabe(
                id=f"{pflanze.id}_rein",
                titel=f"{pflanze.name} ins Winterquartier",
                von="09-15",
                bis="12-05",
                ausloeser={"nacht_unter": pflanze.rein},
                ort=DRAUSSEN,
                setzt=DRINNEN,
                **gemeinsam,
            )
        )
    if pflanze.raus is not None:
        aufgaben.append(
            Aufgabe(
                id=f"{pflanze.id}_raus",
                titel=f"{pflanze.name} nach draußen",
                von="03-10",
                bis="05-31",
                ausloeser={"naechte_ueber": pflanze.raus},
                ort=DRINNEN,
                setzt=DRAUSSEN,
                **gemeinsam,
            )
        )
    return aufgaben


def baue(datei: Mapping[str, Any], optionen: Mapping[str, Any]) -> Katalog:
    """Mitgeliefertes mit den eigenen Änderungen zusammenführen."""
    aus = set(optionen.get(CONF_PLANTS_OFF, ()))
    pflanzen = {
        key: Pflanze(id=key, **{k: v for k, v in werte.items() if k in _PFLANZE_NAMEN})
        for key, werte in datei["pflanzen"].items()
        if key not in aus
    }
    umzuege: list[Aufgabe] = []
    for key, werte in optionen.get(CONF_PLANTS, {}).items():
        pflanze = Pflanze(
            id=key, **{k: v for k, v in werte.items() if k in _PFLANZE_NAMEN}
        )
        pflanze.umzug = pflanze.rein is not None or pflanze.raus is not None
        pflanzen[key] = pflanze
        umzuege += _umzuege(pflanze)

    aenderungen: Mapping[str, Any] = optionen.get(CONF_TASKS, {})
    aufgaben: dict[str, Aufgabe] = {}
    for werte in datei["aufgaben"]:
        eigene = aenderungen.get(werte["id"], {})
        aufgaben[werte["id"]] = _aufgabe({**werte, **eigene}, geaendert=bool(eigene))
    for aufgabe in umzuege:
        for name, wert in aenderungen.get(aufgabe.id, {}).items():
            setattr(aufgabe, name, tuple(wert) if name == "pflanzen" else wert)
        aufgaben[aufgabe.id] = aufgabe
    for key, werte in aenderungen.items():
        if key not in aufgaben and key.startswith(EIGEN) and "titel" in werte:
            aufgaben[key] = _aufgabe({**werte, "id": key})

    for aufgabe in aufgaben.values():
        vorher = aufgabe.pflanzen
        aufgabe.pflanzen = tuple(key for key in vorher if key in pflanzen)
        if vorher and not aufgabe.pflanzen:
            # Alle Pflanzen dieser Aufgabe sind abgewählt
            aufgabe.aktiv = False
        if aufgabe.gruppe not in datei["gruppen"]:
            aufgabe.gruppe = "technik"
    return Katalog(dict(datei["gruppen"]), pflanzen, aufgaben)
