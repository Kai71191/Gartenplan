"""Ein einzelner Termin und sein Zustand."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

OFFEN = "offen"
ERLEDIGT = "erledigt"
AUSGELASSEN = "ausgelassen"
VERFALLEN = "verfallen"

_TAGE = ("datum", "ende", "am", "gemeldet")


@dataclass(slots=True)
class Termin:
    """Wann eine Aufgabe dran ist und was daraus wurde."""

    key: str
    aufgabe: str
    datum: date
    # Letzter sinnvoller Tag, bei eigenen Einträgen offen
    ende: date | None = None
    saison: int = 0
    status: str = OFFEN
    am: date | None = None
    gemeldet: date | None = None
    # Von Hand verschoben
    fest: bool = False
    # Durch Temperatur fällig geworden
    ausgeloest: bool = False
    grund: str = ""
    # Nur bei Einträgen, die in der To-do-Liste angelegt wurden
    titel: str = ""
    wie: str = ""
    # Beim Abhaken umgestellte Töpfe, damit sich das zurücknehmen lässt
    umgestellt: tuple[str, ...] = ()

    @property
    def offen(self) -> bool:
        """Noch nicht abgeschlossen."""
        return self.status == OFFEN

    def as_dict(self) -> dict[str, Any]:
        """Zum Speichern, ohne leere Felder."""
        daten = {key: wert for key, wert in asdict(self).items() if wert}
        for name in _TAGE:
            if name in daten:
                daten[name] = daten[name].isoformat()
        return daten

    @classmethod
    def from_dict(cls, daten: dict[str, Any]) -> Termin:
        """Aus gespeicherten Daten."""
        werte = {"aufgabe": "", **daten}
        for name in _TAGE:
            if werte.get(name):
                werte[name] = date.fromisoformat(werte[name])
        werte["umgestellt"] = tuple(werte.get("umgestellt", ()))
        return cls(**werte)
