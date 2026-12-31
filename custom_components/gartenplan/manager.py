"""Termine planen, Temperatur auswerten und an Fälliges erinnern."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, time, timedelta
from typing import Any
from uuid import uuid4

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfTemperature,
)
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import (
    CONF_HOLIDAYS,
    CONF_INDOORS,
    CONF_MAX,
    CONF_MINUTES,
    CONF_OUTDOOR,
    CONF_REMIND,
    CONF_REST,
    CONF_SHELTER,
    CONF_TARGETS,
    CONF_TIME,
    CONF_WEATHER,
    DEFAULTS,
    DOMAIN,
    DRAUSSEN,
    DRINNEN,
    LOGGER,
    MILD,
    NACHLAUF,
    NAECHTE,
    PUSH_ENDE,
    SIGNAL_UPDATE,
    STORAGE_VERSION,
    VORLAUF,
)
from .katalog import Aufgabe, Katalog, baue, lade_datei
from .notifier import Meldung, async_melde, async_raeume_auf
from .plan import Planer, Regeln, fenster, ist_warm, laufendes_fenster
from .termine import AUSGELASSEN, ERLEDIGT, OFFEN, VERFALLEN, Termin

type GartenplanEntry = ConfigEntry[Gartenplan]

HORIZONT = timedelta(days=365)
ARCHIV = timedelta(days=400)
WOCHENTAGE = (
    "Montag",
    "Dienstag",
    "Mittwoch",
    "Donnerstag",
    "Freitag",
    "Samstag",
    "Sonntag",
)
# Abweichung in Tagen, ab der eine Serie nach dem Abhaken neu verteilt wird
SPIEL = 3


def grad(wert: float) -> str:
    """Temperatur für Texte."""
    text = f"{wert:.1f}".removesuffix(".0").replace(".", ",").replace("-", "−")
    return f"{'0' if text == '−0' else text} °C"


class Gartenplan:
    """Kennt alle Termine und den Zustand der Töpfe."""

    def __init__(self, hass: HomeAssistant, entry: GartenplanEntry) -> None:
        """Noch ohne Daten."""
        self.hass = hass
        self.entry = entry
        self.optionen: dict[str, Any] = {**DEFAULTS, **entry.options}
        self.katalog = Katalog({}, {}, {})
        self.termine: dict[str, Termin] = {}
        self.drinnen: set[str] = set()
        # Winterplatz im Haus statt im Quartier, gilt auch, während der Topf draußen steht
        self.haus: set[str] = set()
        self.aussen: float | None = None
        self.quartier: float | None = None
        self.tief: float | None = None
        self.tief_zeit: datetime | None = None
        self.hoch: float | None = None
        self.gefahr: set[str] = set()
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, DOMAIN)
        self._heute_hoch: float | None = None
        self._gestern_hoch: float | None = None
        self._naechte: dict[str, float] = {}
        self._nacht: dict[str, Any] = {}
        self._geplant: set[str] = set()
        self._signaturen: dict[str, str] = {}
        self._regeln = ""
        self._letzter_push: date | None = None
        self._vorhersage_am: datetime | None = None
        self._unsub: list[CALLBACK_TYPE] = []

    # ------------------------------------------------------------------ Start und Ende

    async def async_start(self) -> None:
        """Gespeichertes laden, planen und auf Änderungen hören."""
        datei = await self.hass.async_add_executor_job(lade_datei)
        self.katalog = baue(datei, self.entry.options)
        await self._async_laden()
        for name in (CONF_OUTDOOR, CONF_SHELTER):
            if entity_id := self.optionen[name]:
                self._messwert(name, self._lies(entity_id))
        self._planen()
        self._aufraeumen()
        self.speichern()

        sensoren = [
            self.optionen[name]
            for name in (CONF_OUTDOOR, CONF_SHELTER)
            if self.optionen[name]
        ]
        if sensoren:
            self._unsub.append(
                async_track_state_change_event(self.hass, sensoren, self._async_gemessen)
            )
        uhrzeit = self.push_uhrzeit
        self._unsub += [
            async_track_time_change(self.hass, self._neuer_tag, 0, 0, 10),
            async_track_time_change(self.hass, self._nacht_vorbei, 9, 0, 5),
            async_track_time_change(
                self.hass, self._async_push_zeit, uhrzeit.hour, uhrzeit.minute, 0
            ),
            async_track_time_interval(
                self.hass, self._async_stuendlich, timedelta(hours=1)
            ),
            async_at_started(self.hass, self._async_gestartet),
        ]

    async def async_stop(self) -> None:
        """Aufhören und den Stand sichern."""
        while self._unsub:
            self._unsub.pop()()
        await self._store.async_save(self._daten())

    async def _async_laden(self) -> None:
        daten = await self._store.async_load()
        if daten is None:
            self.drinnen = set(self.entry.data.get(CONF_INDOORS, ()))
            self.haus = {k for k, p in self.katalog.pflanzen.items() if p.haus}
            # Am Tag der Einrichtung noch nicht erinnern
            self._letzter_push = self.heute
            return
        self.termine = {
            werte["key"]: Termin.from_dict(werte) for werte in daten["termine"]
        }
        self.drinnen = set(daten["drinnen"])
        self.haus = set(daten["haus"])
        self._naechte = daten["naechte"]
        self._nacht = daten["nacht"]
        self._geplant = set(daten["geplant"])
        self._signaturen = daten["signaturen"]
        self._regeln = daten["regeln"]
        if daten["letzter_push"]:
            self._letzter_push = date.fromisoformat(daten["letzter_push"])

    @callback
    def _daten(self) -> dict[str, Any]:
        return {
            "termine": [termin.as_dict() for termin in self.termine.values()],
            "drinnen": sorted(self.drinnen),
            "haus": sorted(self.haus),
            "naechte": self._naechte,
            "nacht": self._nacht,
            "geplant": sorted(self._geplant),
            "signaturen": self._signaturen,
            "regeln": self._regeln,
            "letzter_push": self._letzter_push.isoformat()
            if self._letzter_push
            else None,
        }

    @callback
    def speichern(self, sekunden: float = 5) -> None:
        """Gebündelt schreiben, das schont die SSD."""
        self._store.async_delay_save(self._daten, sekunden)

    @callback
    def _geaendert(self) -> None:
        self.speichern()
        async_dispatcher_send(self.hass, SIGNAL_UPDATE, self)

    # ------------------------------------------------------------------ Abfragen

    @property
    def heute(self) -> date:
        """Heutiger Tag in Ortszeit."""
        return dt_util.now().date()

    @property
    def push_uhrzeit(self) -> time:
        """Eingestellte Uhrzeit der Erinnerung."""
        return dt_util.parse_time(self.optionen[CONF_TIME]) or time(8)

    def aufgabe(self, termin: Termin) -> Aufgabe | None:
        """Aufgabe zu einem Termin, ohne bei eigenen Einträgen."""
        return self.katalog.aufgaben.get(termin.aufgabe)

    def titel(self, termin: Termin) -> str:
        """Überschrift."""
        aufgabe = self.aufgabe(termin)
        return aufgabe.titel if aufgabe else termin.titel

    def wie(self, termin: Termin) -> str:
        """Anleitung."""
        aufgabe = self.aufgabe(termin)
        return aufgabe.wie if aufgabe else termin.wie

    def namen(self, termin: Termin) -> str:
        """Betroffene Pflanzen als Text."""
        aufgabe = self.aufgabe(termin)
        if aufgabe is None:
            return ""
        return ", ".join(
            self.katalog.pflanzen[key].name for key in self.betroffen(aufgabe) or ()
        )

    def beschreibung(self, termin: Termin) -> str:
        """Grund, Pflanzen und Anleitung untereinander."""
        teile = (termin.grund, self.namen(termin), self.wie(termin))
        return "\n\n".join(teil for teil in teile if teil)

    def betroffen(self, aufgabe: Aufgabe) -> list[str] | None:
        """Pflanzen, für die die Aufgabe gerade gilt, None wenn für keine."""
        if not aufgabe.pflanzen:
            return []
        if "quartier_unter" in (aufgabe.ausloeser or {}):
            wahl = [key for key in aufgabe.pflanzen if key in self._in_gefahr()]
            return wahl or None
        wahl = [
            key
            for key in aufgabe.pflanzen
            if aufgabe.ort is None
            or not self.katalog.pflanzen[key].umzug
            or (key in self.drinnen) == (aufgabe.ort == DRINNEN)
        ]
        if "quartier_ueber" in (aufgabe.ausloeser or {}):
            wahl = [key for key in wahl if key in self.im_quartier]
        return wahl or None

    @property
    def im_quartier(self) -> set[str]:
        """Töpfe, die im unbeheizten Winterquartier stehen."""
        return self.drinnen - self.haus

    def _in_gefahr(self) -> set[str]:
        if self.quartier is not None:
            return self.gefahr
        # Ohne Sensor im Quartier nur die Frostempfindlichen nennen
        return {
            key
            for key in self.im_quartier
            if (pflanze := self.katalog.pflanzen.get(key))
            and pflanze.quartier_min is not None
            and pflanze.quartier_min >= 1
        }

    def wartet(self, termin: Termin) -> bool:
        """Wäre dran, braucht aber milderes Wetter."""
        aufgabe = self.aufgabe(termin)
        if not aufgabe or not aufgabe.frostfrei or not termin.offen:
            return False
        if termin.datum > self.heute or (termin.ende and self.heute >= termin.ende):
            return False
        werte = [w for w in (self.hoch, self._heute_hoch, self.aussen) if w is not None]
        if self.hoch is None and self._gestern_hoch is not None:
            # Ohne Vorhersage zählt morgens der Höchstwert von gestern
            werte.append(self._gestern_hoch)
        return bool(werte) and max(werte) < MILD

    def faellig(self, termin: Termin) -> bool:
        """Heute oder früher dran und noch offen."""
        if not termin.offen or termin.datum > self.heute:
            return False
        if termin.aufgabe:
            aufgabe = self.aufgabe(termin)
            if aufgabe is None or self.betroffen(aufgabe) is None:
                return False
        return not self.wartet(termin)

    def eilig(self, termin: Termin) -> bool:
        """Frostgefahr."""
        aufgabe = self.aufgabe(termin)
        arten = (aufgabe.ausloeser or {}) if aufgabe else {}
        return termin.ausgeloest and not {"nacht_unter", "quartier_unter"}.isdisjoint(
            arten
        )

    def faellige(self) -> list[Termin]:
        """Alles Fällige, Dringendes zuerst."""
        return sorted(
            filter(self.faellig, self.termine.values()),
            key=lambda t: (not self.eilig(t), t.datum, t.key),
        )

    def kommende(self, tage: int | None = None) -> list[Termin]:
        """Offene Termine in der Zukunft, der nächste zuerst."""
        heute = self.heute
        bis = heute + (HORIZONT if tage is None else timedelta(tage))
        return sorted(
            (
                termin
                for termin in self.termine.values()
                if termin.offen and heute < termin.datum <= bis
            ),
            key=lambda t: (t.datum, t.key),
        )

    # ------------------------------------------------------------------ Planen

    @property
    def regeln(self) -> Regeln:
        """Eingestellte Verteilung."""
        return Regeln(
            max_pro_tag=int(self.optionen[CONF_MAX]),
            max_minuten=int(self.optionen[CONF_MINUTES]),
            ruhetage=frozenset(int(tag) for tag in self.optionen[CONF_REST]),
            feiertage_frei=bool(self.optionen[CONF_HOLIDAYS]),
        )

    def _planer(self) -> Planer:
        """Planer, der die schon vergebenen Tage kennt."""
        planer = Planer(self.regeln)
        for termin in self.termine.values():
            if not termin.offen or termin.datum < self.heute:
                continue
            aufgabe = self.aufgabe(termin)
            # Temperaturaufgaben haben nur ein spätestes Datum und belegen keinen Tag
            if aufgabe is None or aufgabe.ausloeser is None:
                planer.belegt[termin.datum].append(aufgabe.dauer if aufgabe else 20)
        return planer

    def _planen(self) -> None:
        """Fehlende Termine der nächsten zwölf Monate anlegen."""
        heute, ab = self.heute, self.heute + timedelta(days=1)
        neu = {key: a.signatur for key, a in self.katalog.aufgaben.items()}
        geaendert = {key for key, alt in self._signaturen.items() if neu.get(key) != alt}
        regeln = self.regeln.signatur
        alles = bool(self._regeln) and self._regeln != regeln
        self._signaturen, self._regeln = neu, regeln
        for termin in list(self.termine.values()):
            if not termin.aufgabe:
                continue
            aufgabe = self.aufgabe(termin)
            if termin.aufgabe in geaendert:
                weg = termin.offen or termin.status == VERFALLEN
            else:
                weg = (
                    alles
                    and termin.offen
                    and termin.datum > heute
                    and not (termin.fest or termin.ausgeloest)
                    and (aufgabe is None or aufgabe.ausloeser is None)
                )
            if weg:
                del self.termine[termin.key]
                self._geplant.discard(f"{termin.aufgabe}:{termin.saison}")
        self._geplant -= {k for k in self._geplant if k.rpartition(":")[0] in geaendert}

        einmal: list[tuple[Aufgabe, int, date, date]] = []
        serien: list[tuple[Aufgabe, int, date, date]] = []
        for aufgabe in self.katalog.aufgaben.values():
            if not aufgabe.aktiv or aufgabe.nur_ausloeser:
                continue
            for saison in range(heute.year - 1, heute.year + 2):
                start, ende = fenster(aufgabe.von, aufgabe.bis, saison)
                if ende < ab or start > heute + HORIZONT:
                    continue
                if (marke := f"{aufgabe.id}:{saison}") in self._geplant:
                    continue
                self._geplant.add(marke)
                if aufgabe.alle_tage:
                    serien.append((aufgabe, saison, start, ende))
                elif marke in self.termine:
                    continue
                elif aufgabe.ausloeser:
                    self._lege_an(marke, aufgabe, saison, ende, ende)
                else:
                    einmal.append((aufgabe, saison, start, ende))

        planer = self._planer()
        # Zuerst, was wenig Auswahl hat: lange Arbeiten und kurze Zeitfenster
        einmal.sort(key=lambda x: (x[0].dauer <= planer.regeln.max_minuten, x[3] - x[2]))
        for aufgabe, saison, start, ende in einmal:
            fruehestens = max(start, ab)
            ziel = fruehestens + (ende - fruehestens) / 3
            wann = planer.setze(aufgabe.dauer, fruehestens, ende, ziel)
            self._lege_an(f"{aufgabe.id}:{saison}", aufgabe, saison, wann, ende)
        for aufgabe, saison, start, ende in sorted(serien, key=lambda x: x[2]):
            letzte = [
                t.am
                for t in self.termine.values()
                if t.aufgabe == aufgabe.id and t.status == ERLEDIGT and t.am
            ]
            ziel = max(start, ab)
            if letzte:
                ziel = max(ziel, max(letzte) + timedelta(aufgabe.alle_tage))
            self._serie(planer, aufgabe, saison, max(start, ab), ende, ziel)

    def _serie(
        self,
        planer: Planer,
        aufgabe: Aufgabe,
        saison: int,
        start: date,
        ende: date,
        ziel: date,
    ) -> None:
        for wann in planer.serie(aufgabe.dauer, start, ende, aufgabe.alle_tage, ziel):
            key = f"{aufgabe.id}:{saison}:{wann.isoformat()}"
            self._lege_an(key, aufgabe, saison, wann, ende)

    def _lege_an(
        self, key: str, aufgabe: Aufgabe, saison: int, datum: date, ende: date
    ) -> Termin:
        termin = Termin(key, aufgabe.id, datum, ende, saison)
        self.termine[key] = termin
        return termin

    def _aufraeumen(self) -> bool:
        """Versäumtes, Überholtes und sehr Altes abschließen."""
        heute = self.heute
        vorher = {key: termin.status for key, termin in self.termine.items()}
        neueste: dict[str, date] = {}
        for termin in self.termine.values():
            if termin.offen and termin.datum <= heute:
                neueste[termin.aufgabe] = max(
                    termin.datum, neueste.get(termin.aufgabe, termin.datum)
                )
        for termin in list(self.termine.values()):
            if not termin.offen:
                if termin.am and heute - termin.am > ARCHIV:
                    del self.termine[termin.key]
                continue
            if not termin.aufgabe:
                continue
            aufgabe = self.aufgabe(termin)
            if aufgabe is None or not aufgabe.aktiv:
                del self.termine[termin.key]
                continue
            start = laufendes_fenster(aufgabe.von, aufgabe.bis, heute)
            if (
                aufgabe.setzt
                and self.betroffen(aufgabe) is None
                and (start or termin.datum <= heute)
            ):
                # Alle Töpfe stehen schon richtig
                self._schliesse(termin, ERLEDIGT)
                continue
            frist = max(termin.ende or termin.datum, termin.datum)
            if not aufgabe.nur_ausloeser:
                frist += timedelta(NACHLAUF)
            ueberholt = aufgabe.alle_tage and termin.datum < neueste.get(
                aufgabe.id, termin.datum
            )
            if heute > frist or ueberholt:
                self._schliesse(termin, VERFALLEN)
        self._geplant = {
            marke
            for marke in self._geplant
            if int(marke.rpartition(":")[2]) >= heute.year - 2
        }
        return vorher != {key: termin.status for key, termin in self.termine.items()}

    def _schliesse(self, termin: Termin, status: str) -> None:
        termin.status = status
        termin.am = self.heute

    # ------------------------------------------------------------------ Temperatur

    def _lies(self, entity_id: str) -> float | None:
        zustand = self.hass.states.get(entity_id)
        if zustand is None or zustand.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None
        try:
            wert = float(zustand.state)
        except ValueError:
            return None
        einheit = zustand.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
        if einheit == UnitOfTemperature.FAHRENHEIT:
            wert = TemperatureConverter.convert(wert, einheit, UnitOfTemperature.CELSIUS)
        return wert

    def _messwert(self, name: str, wert: float | None) -> bool:
        """Wert übernehmen, True wenn er etwas auslösen könnte."""
        if name == CONF_SHELTER:
            self.quartier = wert
            return self._pruefe_quartier() or wert is not None
        self.aussen = wert
        if wert is None:
            return False
        jetzt = dt_util.now()
        neu = False
        if self._heute_hoch is None or wert > self._heute_hoch:
            self._heute_hoch = wert
            neu = True
        if jetzt.hour >= 18 or jetzt.hour < 9:
            morgen = jetzt.date() + timedelta(days=1 if jetzt.hour >= 18 else 0)
            nacht = self._nacht
            if nacht.get("datum") != morgen.isoformat():
                spaet = 5 <= jetzt.hour < 9
                self._nacht = {"datum": morgen.isoformat(), "tief": wert, "luecke": spaet}
                neu = True
            elif wert < nacht["tief"]:
                nacht["tief"] = wert
                neu = True
            if neu:
                # Wird beim Beenden geschrieben, sonst höchstens alle paar Stunden
                self.speichern(6 * 3600)
        grenzen = [
            aufgabe.ausloeser["nacht_unter"]
            for aufgabe in self.katalog.aufgaben.values()
            if aufgabe.ausloeser and "nacht_unter" in aufgabe.ausloeser
        ]
        return neu or any(wert <= grenze for grenze in grenzen)

    def _pruefe_quartier(self) -> bool:
        """Töpfe suchen, denen es im Winterquartier zu kalt wird."""
        vorher = set(self.gefahr)
        if self.quartier is None:
            self.gefahr = set()
        else:
            for key in self.im_quartier:
                pflanze = self.katalog.pflanzen.get(key)
                if pflanze is None or pflanze.quartier_min is None:
                    continue
                if self.quartier <= pflanze.quartier_min:
                    self.gefahr.add(key)
                elif self.quartier > pflanze.quartier_min + 0.5:
                    self.gefahr.discard(key)
            self.gefahr &= self.im_quartier
        return self.gefahr != vorher

    def _grund(self, aufgabe: Aufgabe) -> str | None:
        """Warum die Temperatur die Aufgabe jetzt auslöst, sonst None."""
        art, grenze = next(iter((aufgabe.ausloeser or {}).items()))
        if art == "quartier_unter":
            if self.quartier is not None:
                return (
                    f"Im Winterquartier sind es {grad(self.quartier)}."
                    if self.gefahr
                    else None
                )
            if not self.optionen[CONF_SHELTER] and (kalt := self._kalt(grenze)):
                return f"{kalt} Bitte im Winterquartier nach dem Thermometer sehen."
            return None
        if art == "quartier_ueber":
            if self.quartier is not None and self.quartier >= grenze:
                return f"Im Winterquartier sind es {grad(self.quartier)}."
            return None
        if art == "nacht_unter":
            return self._kalt(grenze)
        if art == "naechte_ueber":
            heute = self.heute
            stand = heute if heute.isoformat() in self._naechte else heute - timedelta(1)
            if not ist_warm(self._naechte, stand, grenze, NAECHTE):
                return None
            if self.tief is not None and self.tief <= grenze:
                return None
            return f"{NAECHTE} Nächte in Folge wärmer als {grad(grenze)}."
        werte = [w for w in (self.hoch, self._heute_hoch, self.aussen) if w is not None]
        if werte and max(werte) >= grenze:
            return f"Heute bis {grad(max(werte))}."
        return None

    def _kalt(self, grenze: float) -> str | None:
        if self.aussen is not None and self.aussen <= grenze:
            return f"Draußen sind es {grad(self.aussen)}."
        if self.tief is not None and self.tief <= grenze:
            wann = ""
            if self.tief_zeit:
                zeit = dt_util.as_local(self.tief_zeit)
                wann = f" am {WOCHENTAGE[zeit.weekday()]} gegen {zeit.hour} Uhr"
            return f"Vorhersage: {grad(self.tief)}{wann}."
        return None

    def _ausloesen(self) -> list[Termin]:
        """Aufgaben, deren Temperatur erreicht ist, fällig machen."""
        heute = self.heute
        neu: list[Termin] = []
        for aufgabe in self.katalog.aufgaben.values():
            if not aufgabe.aktiv or not aufgabe.ausloeser:
                continue
            lauf = laufendes_fenster(aufgabe.von, aufgabe.bis, heute)
            if lauf is None or self.betroffen(aufgabe) is None:
                continue
            if (grund := self._grund(aufgabe)) is None:
                continue
            if aufgabe.nur_ausloeser:
                pause = timedelta(max(1, aufgabe.pause))
                for termin in self.termine.values():
                    if termin.aufgabe == aufgabe.id and termin.offen:
                        termin.grund = grund
                if any(
                    termin.offen or (termin.am and heute - termin.am < pause)
                    for termin in self.termine.values()
                    if termin.aufgabe == aufgabe.id
                ):
                    continue
                termin = self._lege_an(
                    f"{aufgabe.id}:{heute.isoformat()}",
                    aufgabe,
                    lauf[0].year,
                    heute,
                    heute + timedelta(max(0, aufgabe.gilt)),
                )
            else:
                gefunden = self.termine.get(f"{aufgabe.id}:{lauf[0].year}")
                if gefunden is None or not gefunden.offen:
                    continue
                if gefunden.ausgeloest:
                    # Schon fällig, nur den aktuellen Wert nennen
                    gefunden.grund = grund
                    continue
                termin = gefunden
                termin.datum = heute
                termin.gemeldet = None
            termin.ausgeloest = True
            termin.grund = grund
            neu.append(termin)
        return neu

    async def async_vorhersage(self) -> None:
        """Tiefst- und Höchstwert aus der Wettervorhersage holen."""
        entity_id = self.optionen[CONF_WEATHER]
        zustand = self.hass.states.get(entity_id) if entity_id else None
        if zustand is None or zustand.state == STATE_UNAVAILABLE:
            self._vorhersage_verfallen()
            return
        kann = int(zustand.attributes.get("supported_features", 0))
        jetzt = dt_util.now()
        for typ, bit in (("hourly", 2), ("daily", 1)):
            if not kann & bit:
                continue
            try:
                antwort = await self.hass.services.async_call(
                    "weather",
                    "get_forecasts",
                    {"entity_id": entity_id, "type": typ},
                    blocking=True,
                    return_response=True,
                )
            except (HomeAssistantError, ServiceValidationError, TimeoutError) as err:
                LOGGER.debug("Vorhersage %s nicht verfügbar: %s", typ, err)
                continue
            zeilen = ((antwort or {}).get(entity_id) or {}).get("forecast") or []
            if self._werte_aus(typ, zeilen, jetzt):
                self._vorhersage_am = jetzt
                return
        self._vorhersage_verfallen()

    def _vorhersage_verfallen(self) -> None:
        """Alte Vorhersagen nicht ewig weiterverwenden."""
        if self._vorhersage_am is None or dt_util.now() - self._vorhersage_am > timedelta(
            hours=12
        ):
            self.tief = self.tief_zeit = self.hoch = None

    def _werte_aus(self, typ: str, zeilen: Iterable[Any], jetzt: datetime) -> bool:
        tiefs: list[tuple[float, datetime]] = []
        hochs: list[float] = []
        for zeile in zeilen:
            zeit = dt_util.parse_datetime(str(zeile.get("datetime")))
            if zeit is None:
                continue
            zeit = dt_util.as_local(zeit)
            oben = zeile.get("temperature")
            unten = zeile.get("templow") if typ == "daily" else oben
            if typ == "daily":
                passt = jetzt.date() <= zeit.date() <= jetzt.date() + timedelta(1)
            else:
                passt = (
                    jetzt - timedelta(hours=1) <= zeit <= jetzt + timedelta(hours=VORLAUF)
                )
            if passt and unten is not None:
                tiefs.append((float(unten), zeit))
            if zeit.date() == jetzt.date() and oben is not None:
                hochs.append(float(oben))
        if not tiefs:
            return False
        self.tief, zeit = min(tiefs)
        self.tief_zeit = zeit if typ == "hourly" else None
        self.hoch = max(hochs, default=None)
        return True

    # ------------------------------------------------------------------ Zeitgeber

    async def _async_gestartet(self, hass: HomeAssistant) -> None:
        await self.async_vorhersage()
        self.pruefen()
        jetzt = dt_util.now()
        if (
            self._letzter_push != jetzt.date()
            and self.push_uhrzeit <= jetzt.time()
            and jetzt.hour < PUSH_ENDE
        ):
            await self.async_erinnern()

    async def _async_stuendlich(self, _jetzt: datetime) -> None:
        # Auch einen unveränderten Wert mitzählen, sonst fehlt er für die Nacht
        for name in (CONF_OUTDOOR, CONF_SHELTER):
            if entity_id := self.optionen[name]:
                self._messwert(name, self._lies(entity_id))
        await self.async_vorhersage()
        self.pruefen()
        async_dispatcher_send(self.hass, SIGNAL_UPDATE, self)

    async def _async_push_zeit(self, _jetzt: datetime) -> None:
        await self.async_vorhersage()
        self.pruefen(sofort=False)
        await self.async_erinnern()

    @callback
    def _neuer_tag(self, _jetzt: datetime) -> None:
        self._gestern_hoch, self._heute_hoch = self._heute_hoch, self.aussen
        self._entzerren()
        self._planen()
        self.pruefen()
        self._geaendert()

    def _entzerren(self) -> None:
        """Was gestern auf mildes Wetter wartete, wieder auf freie Tage verteilen.

        Sonst wäre nach einer Frostwoche alles auf einmal fällig.
        """
        heute = self.heute
        for termin in sorted(self.termine.values(), key=lambda t: (t.datum, t.key)):
            aufgabe = self.aufgabe(termin)
            if (
                not termin.offen
                or termin.fest
                or termin.gemeldet
                or termin.datum >= heute
                or aufgabe is None
                or not aufgabe.frostfrei
                or self.betroffen(aufgabe) is None
            ):
                continue
            ende = max(heute, min(termin.ende or heute, heute + timedelta(7)))
            termin.datum = self._planer().setze(aufgabe.dauer, heute, ende, heute)

    @callback
    def _nacht_vorbei(self, _jetzt: datetime) -> None:
        """Tiefstwert der letzten Nacht festhalten."""
        heute = self.heute
        nacht = self._nacht
        if (
            nacht.get("datum") == heute.isoformat()
            and not nacht["luecke"]
            and self.aussen is not None
        ):
            self._naechte[heute.isoformat()] = round(nacht["tief"], 1)
        ab = (heute - timedelta(days=14)).isoformat()
        self._naechte = {tag: wert for tag, wert in self._naechte.items() if tag >= ab}
        self._nacht = {}
        self.pruefen()
        self.speichern()

    @callback
    def _async_gemessen(self, event: Event[Any]) -> None:
        entity_id = event.data["entity_id"]
        vorher = set(self.gefahr), self.quartier is None
        for name in (CONF_OUTDOOR, CONF_SHELTER):
            if self.optionen[name] == entity_id and self._messwert(
                name, self._lies(entity_id)
            ):
                self.pruefen()
        if vorher != (self.gefahr, self.quartier is None):
            async_dispatcher_send(self.hass, SIGNAL_UPDATE, self)

    @callback
    def pruefen(self, sofort: bool = True) -> None:
        """Temperatur und Fristen auswerten, Frostwarnungen gleich verschicken."""
        neu = self._ausloesen()
        if self._aufraeumen() or neu:
            self._geaendert()
        jetzt = dt_util.now()
        dringend = [t for t in neu if self.eilig(t) and self.faellig(t)]
        if (
            sofort
            and dringend
            and self.hass.is_running
            and self.push_uhrzeit <= jetzt.time()
            and jetzt.hour < PUSH_ENDE
        ):
            self.entry.async_create_task(
                self.hass, self.async_verschicken(dringend), "gartenplan push"
            )

    # ------------------------------------------------------------------ Erinnern

    async def async_erinnern(self) -> None:
        """Tägliche Erinnerung an Neues und nach ein paar Tagen an Liegengebliebenes."""
        heute = self.heute
        alle = int(self.optionen[CONF_REMIND])
        self._letzter_push = heute
        dran = [
            termin
            for termin in self.faellige()
            if termin.gemeldet is None
            or (self.eilig(termin) and termin.gemeldet < heute)
            or (alle and (heute - termin.gemeldet).days >= alle)
        ]
        await self.async_verschicken(dran)
        self.speichern()

    async def async_verschicken(self, termine: list[Termin]) -> None:
        """Termine melden und merken, dass sie gemeldet sind."""
        if not termine:
            return
        for termin in termine:
            termin.gemeldet = self.heute
        self.speichern()
        await async_melde(
            self.hass,
            self.optionen[CONF_TARGETS],
            [
                Meldung(
                    key=termin.key,
                    titel=self.titel(termin),
                    text=self.beschreibung(termin),
                    eilig=self.eilig(termin),
                )
                for termin in termine
            ],
        )

    # ------------------------------------------------------------------ Bedienung

    def _hole(self, key: str) -> Termin:
        if (termin := self.termine.get(key)) is None:
            raise ServiceValidationError("Diesen Termin gibt es nicht mehr.")
        return termin

    @callback
    def _nach_bedienung(self, termin: Termin) -> None:
        self._aufraeumen()
        self._geaendert()
        if not self.faellig(termin):
            self.entry.async_create_task(
                self.hass,
                async_raeume_auf(self.hass, self.optionen[CONF_TARGETS], termin.key),
                "gartenplan push entfernen",
            )

    @callback
    def erledigen(self, key: str) -> None:
        """Abhaken, Töpfe umstellen und Folgetermine nachziehen."""
        termin = self._hole(key)
        if termin.status == ERLEDIGT:
            return
        aufgabe = self.aufgabe(termin)
        if aufgabe and aufgabe.setzt:
            termin.umgestellt = tuple(self.betroffen(aufgabe) or ())
            self._stelle(termin.umgestellt, aufgabe.setzt == DRINNEN)
        self._schliesse(termin, ERLEDIGT)
        if aufgabe:
            if aufgabe.alle_tage:
                self._nachziehen(aufgabe, termin)
            self._folgen(aufgabe)
        self._nach_bedienung(termin)

    def _nachziehen(self, aufgabe: Aufgabe, fertig: Termin) -> None:
        """Den Abstand einer Serie ab dem heutigen Abhaken neu rechnen."""
        heute = self.heute
        offen = [
            termin
            for termin in self.termine.values()
            if termin.offen
            and termin.aufgabe == aufgabe.id
            and termin.saison == fertig.saison
        ]
        for termin in offen:
            if termin.datum <= heute:
                del self.termine[termin.key]
        spaeter = sorted((t for t in offen if t.datum > heute), key=lambda t: t.datum)
        ziel = heute + timedelta(aufgabe.alle_tage)
        spiel = min(SPIEL, max(1, aufgabe.alle_tage // 5))
        if spaeter and abs((spaeter[0].datum - ziel).days) <= spiel:
            return
        for termin in spaeter:
            del self.termine[termin.key]
        if fertig.ende and ziel <= fertig.ende:
            self._serie(
                self._planer(),
                aufgabe,
                fertig.saison,
                heute + timedelta(1),
                fertig.ende,
                ziel,
            )

    def _folgen(self, fertig: Aufgabe) -> None:
        """Aufgaben, die in festem Abstand folgen, verschieben."""
        for aufgabe in self.katalog.aufgaben.values():
            if not aufgabe.nach or aufgabe.nach["aufgabe"] != fertig.id:
                continue
            offen = [
                termin
                for termin in self.termine.values()
                if termin.offen and termin.aufgabe == aufgabe.id and not termin.fest
            ]
            if not offen:
                continue
            termin = min(offen, key=lambda t: t.datum)
            start = self.heute + timedelta(int(aufgabe.nach["tage"]))
            planer = self._planer()
            termin.datum = planer.setze(
                aufgabe.dauer, start, start + timedelta(7), start + timedelta(1)
            )
            termin.ende = max(termin.ende or termin.datum, termin.datum)

    @callback
    def zuruecknehmen(self, key: str) -> None:
        """Doch noch nicht erledigt."""
        termin = self._hole(key)
        if termin.offen:
            return
        aufgabe = self.aufgabe(termin)
        if aufgabe and aufgabe.setzt and termin.umgestellt:
            self._stelle(termin.umgestellt, aufgabe.setzt == DRAUSSEN)
        termin.umgestellt = ()
        termin.status = OFFEN
        termin.am = None
        self._nach_bedienung(termin)

    @callback
    def auslassen(self, key: str) -> None:
        """Dieses Mal überspringen."""
        termin = self._hole(key)
        if not termin.aufgabe:
            del self.termine[key]
        else:
            self._schliesse(termin, AUSGELASSEN)
        self._nach_bedienung(termin)

    @callback
    def verschieben(self, key: str, datum: date) -> None:
        """Auf einen anderen Tag legen."""
        termin = self._hole(key)
        if not termin.offen:
            raise ServiceValidationError("Der Termin ist schon abgeschlossen.")
        termin.datum = max(datum, self.heute)
        termin.fest = True
        termin.gemeldet = None
        self._nach_bedienung(termin)

    @callback
    def anlegen(self, titel: str, datum: date | None = None, wie: str = "") -> Termin:
        """Einmaligen eigenen Eintrag anlegen."""
        key = f"notiz:{uuid4().hex}"
        termin = Termin(key, "", datum or self.heute, titel=titel, wie=wie)
        self.termine[key] = termin
        self._geaendert()
        return termin

    @callback
    def aendern(self, key: str, titel: str, wie: str) -> None:
        """Text eines eigenen Eintrags ändern."""
        termin = self._hole(key)
        if not termin.aufgabe and (termin.titel, termin.wie) != (titel, wie):
            termin.titel, termin.wie = titel, wie
            self._geaendert()

    def _stelle(self, pflanzen: Iterable[str], drinnen: bool) -> None:
        if drinnen:
            self.drinnen |= set(pflanzen)
        else:
            self.drinnen -= set(pflanzen)
        self._pruefe_quartier()

    @callback
    def umstellen(self, pflanze: str, drinnen: bool, haus: bool | None = None) -> None:
        """Topf von Hand als draußen, im Quartier oder im Haus führen."""
        if pflanze not in self.katalog.pflanzen:
            raise ServiceValidationError("Diese Pflanze gibt es nicht.")
        if haus is not None:
            self.haus = self.haus | {pflanze} if haus else self.haus - {pflanze}
        self._stelle((pflanze,), drinnen)
        self.pruefen()
        self._geaendert()
