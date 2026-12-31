"""Verteilung der Termine über das Jahr."""

from collections import Counter
from datetime import date

from custom_components.gartenplan.katalog import baue, lade_datei
from custom_components.gartenplan.plan import (
    Planer,
    Regeln,
    feiertage,
    fenster,
    laufendes_fenster,
)

from .conftest import DRINNEN


def test_fenster_ueber_silvester():
    assert fenster("11-01", "04-15", 2026) == (date(2026, 11, 1), date(2027, 4, 15))
    assert laufendes_fenster("11-01", "04-15", date(2027, 1, 5))[0] == date(2026, 11, 1)
    assert laufendes_fenster("11-01", "04-15", date(2027, 6, 1)) is None
    assert fenster("02-01", "02-29", 2027)[1] == date(2027, 2, 28)


def test_feiertage():
    tage = feiertage(2027)
    # Karfreitag, Ostermontag, Himmelfahrt, Pfingstmontag
    assert {
        date(2027, 3, 26),
        date(2027, 3, 29),
        date(2027, 5, 6),
        date(2027, 5, 17),
    } <= (tage)
    assert date(2028, 4, 17) in feiertage(2028)


def test_planer_lockert_regeln():
    planer = Planer(Regeln(max_pro_tag=1, ruhetage=frozenset(range(7))))
    sonntag = date(2027, 1, 10)
    assert planer.setze(30, sonntag, sonntag, sonntag) == sonntag
    assert planer.setze(300, sonntag, sonntag, sonntag) == sonntag


def test_katalog_vollstaendig():
    katalog = baue(lade_datei(), {})
    assert len(katalog.pflanzen) == 68
    genutzt = Counter(p for a in katalog.aufgaben.values() for p in a.pflanzen)
    assert not [key for key in katalog.pflanzen if not genutzt[key]]
    assert all(pflanze.info for pflanze in katalog.pflanzen.values())
    for aufgabe in katalog.aufgaben.values():
        assert aufgabe.wie, aufgabe.id
        assert len(aufgabe.titel) <= 100
        if aufgabe.nach:
            assert aufgabe.nach["aufgabe"] in katalog.aufgaben
        if aufgabe.setzt:
            assert all(katalog.pflanzen[p].umzug for p in aufgabe.pflanzen)


async def test_jahr_verteilt(hass, start, push):
    """Höchstens zwei am Tag, Sonn- und Feiertage frei, alles im Fenster."""
    entry = await start("2026-12-31T10:00:00+01:00", drinnen=DRINNEN)
    plan = entry.runtime_data
    je_tag = Counter()
    for termin in plan.termine.values():
        aufgabe = plan.aufgabe(termin)
        assert termin.datum <= termin.ende
        if aufgabe.ausloeser:
            continue
        je_tag[termin.datum] += 1
        assert termin.datum.weekday() != 6
        assert termin.datum not in feiertage(termin.datum.year)
        assert laufendes_fenster(aufgabe.von, aufgabe.bis, termin.datum)
    assert max(je_tag.values()) <= 2
    assert sum(je_tag.values()) > 110
    # Fast überall steht nur eine Aufgabe am Tag
    assert sum(1 for n in je_tag.values() if n > 1) < 8
    je_monat = Counter((t.year, t.month) for t in je_tag)
    assert min(je_monat[(2027, m)] for m in range(1, 13)) >= 2
    # Am Tag der Einrichtung kommt noch keine Erinnerung
    assert push.alle == []
    # Jede Aufgabe außer den reinen Ereignissen hat einen Termin
    geplant = {t.aufgabe for t in plan.termine.values()}
    fehlt = {
        a.id
        for a in plan.katalog.aufgaben.values()
        if not a.nur_ausloeser and a.id not in geplant
    }
    assert fehlt == set()


async def test_plan_bleibt_stabil(hass, start, stelle, push):
    """Neustart und neuer Tag verschieben nichts."""
    entry = await start("2027-01-02T10:00:00+01:00")
    vorher = {k: t.datum for k, t in entry.runtime_data.termine.items()}
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert {k: t.datum for k, t in entry.runtime_data.termine.items()} == vorher
    await stelle("2027-01-03T10:00:00+01:00")
    nachher = {k: t.datum for k, t in entry.runtime_data.termine.items()}
    assert {k: v for k, v in nachher.items() if k in vorher} == vorher
