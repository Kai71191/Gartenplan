"""Zeitfenster berechnen und Aufgaben auf Tage verteilen, ohne Home Assistant."""

from __future__ import annotations

from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import lru_cache
from typing import Any

SAMSTAG = 5
LANG = 40


def tag(mmtt: str, jahr: int) -> date:
    """Aus „02-29“ einen Tag machen, der in jedem Jahr gültig ist."""
    monat, tage = (int(teil) for teil in mmtt.split("-"))
    return date(jahr, monat, min(tage, monthrange(jahr, monat)[1]))


def fenster(von: str, bis: str, jahr: int) -> tuple[date, date]:
    """Zeitfenster, das in diesem Jahr beginnt, auch über Silvester hinweg."""
    start, ende = tag(von, jahr), tag(bis, jahr)
    return start, ende if ende >= start else tag(bis, jahr + 1)


def laufendes_fenster(von: str, bis: str, heute: date) -> tuple[date, date] | None:
    """Fenster, in dem der Tag liegt."""
    for jahr in (heute.year - 1, heute.year):
        start, ende = fenster(von, bis, jahr)
        if start <= heute <= ende:
            return start, ende
    return None


@lru_cache(maxsize=8)
def feiertage(jahr: int) -> frozenset[date]:
    """Bundesweite Feiertage, dazu Heiligabend und Silvester."""
    a, b, c = jahr % 19, jahr // 100, jahr % 100
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    monat, rest = divmod(h + m - 7 * n + 114, 31)
    ostern = date(jahr, monat, rest + 1)
    fest = ("01-01", "05-01", "10-03", "12-24", "12-25", "12-26", "12-31")
    return frozenset(
        {tag(mmtt, jahr) for mmtt in fest}
        | {ostern + timedelta(tage) for tage in (-2, 1, 39, 50)}
    )


@dataclass(slots=True)
class Regeln:
    """Wie viel an welchem Tag sein darf."""

    max_pro_tag: int = 2
    max_minuten: int = 60
    ruhetage: frozenset[int] = frozenset({6})
    feiertage_frei: bool = True

    @property
    def signatur(self) -> str:
        """Ändert sich, sobald neu verteilt werden muss."""
        ruhe = "".join(str(tag) for tag in sorted(self.ruhetage))
        return f"{self.max_pro_tag}|{self.max_minuten}|{ruhe}|{self.feiertage_frei}"


@dataclass(slots=True)
class Planer:
    """Sucht für jede Aufgabe den ruhigsten Tag in ihrem Zeitfenster."""

    regeln: Regeln
    belegt: dict[date, list[int]] = field(default_factory=lambda: defaultdict(list))

    def frei(self, wann: date) -> bool:
        """Ob an dem Tag überhaupt gearbeitet wird."""
        if wann.weekday() in self.regeln.ruhetage:
            return False
        return not (self.regeln.feiertage_frei and wann in feiertage(wann.year))

    def _anzahl(self, wann: date) -> int:
        return len(self.belegt.get(wann, ()))

    def _kosten(self, wann: date, dauer: int, ziel: date, locker: int) -> float | None:
        anzahl = self._anzahl(wann)
        if locker < 3 and not self.frei(wann):
            return None
        if locker < 2 and anzahl >= self.regeln.max_pro_tag:
            return None
        if locker < 1:
            grenze = self.regeln.max_minuten * (2.5 if wann.weekday() >= SAMSTAG else 1)
            if sum(self.belegt.get(wann, ())) + dauer > grenze:
                return None
        kosten = 40.0 * anzahl
        for abstand, gewicht in ((1, 6), (2, 2)):
            kosten += gewicht * sum(
                self._anzahl(wann + timedelta(n)) for n in (-abstand, abstand)
            )
        # Lange Arbeiten lieber samstags, kurze dafür unter der Woche
        if (dauer >= LANG) != (wann.weekday() >= SAMSTAG):
            kosten += 8 if dauer >= LANG else 5
        return kosten + abs((wann - ziel).days) * 0.6

    def setze(self, dauer: int, start: date, ende: date, ziel: date) -> date:
        """Besten Tag wählen und belegen.

        Geht es nicht anders, fallen der Reihe nach die Grenzen für Minuten,
        Anzahl und freie Tage.
        """
        tage = [start + timedelta(n) for n in range(max(0, (ende - start).days) + 1)]
        for locker in range(4):
            wahl = [
                (kosten, wann)
                for wann in tage
                if (kosten := self._kosten(wann, dauer, ziel, locker)) is not None
            ]
            if wahl:
                break
        wann = min(wahl)[1]
        self.belegt[wann].append(dauer)
        return wann

    def serie(
        self, dauer: int, start: date, ende: date, alle: int, ziel: date
    ) -> list[date]:
        """Wiederkehrende Termine im ungefähren Abstand verteilen."""
        spanne = min(3, max(1, alle // 5))
        termine: list[date] = []
        while ziel <= ende:
            wann = self.setze(
                dauer,
                max(start, ziel - timedelta(spanne)),
                min(ende, ziel + timedelta(spanne)),
                ziel,
            )
            termine.append(wann)
            ziel = max(wann + timedelta(alle), ziel + timedelta(1))
        return termine


def ist_warm(naechte: dict[str, Any], heute: date, grenze: float, anzahl: int) -> bool:
    """Ob die letzten Nächte alle gemessen wurden und wärmer als die Grenze waren."""
    werte = [naechte.get((heute - timedelta(n)).isoformat()) for n in range(anzahl)]
    return all(wert is not None and wert > grenze for wert in werte)
