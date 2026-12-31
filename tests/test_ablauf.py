"""Abhaken, Verschieben, Serien und Erinnerungen."""

from datetime import date, timedelta

from homeassistant.exceptions import ServiceValidationError
import pytest

from .conftest import DOMAIN


def einer(plan, aufgabe, status="offen"):
    """Frühester Termin einer Aufgabe."""
    return min(
        (t for t in plan.termine.values() if t.aufgabe == aufgabe and t.status == status),
        key=lambda t: t.datum,
    )


async def test_erinnerung_mit_knoepfen(hass, start, stelle, push):
    entry = await start("2027-01-02T10:00:00+01:00")
    plan = entry.runtime_data
    termin = einer(plan, "winterschutz_kontrolle")
    await stelle(f"{termin.datum}T08:30:00+01:00")
    daten = next(d for d in push.alle if d["title"] == "Winterschutz kontrollieren")
    assert "Vlies" in daten["message"]
    assert [a["title"] for a in daten["data"]["actions"]] == [
        "Erledigt",
        "Morgen",
        "In 3 Tagen",
    ]
    assert daten["data"]["url"] == "/gartenplan"

    # Morgen
    aktion = daten["data"]["actions"][1]["action"]
    hass.bus.async_fire("mobile_app_notification_action", {"action": aktion})
    await hass.async_block_till_done()
    assert termin.datum == plan.heute + timedelta(1)
    assert daten["data"]["tag"] in push.weg

    # Am nächsten Tag kommt sie wieder, danach abhaken
    anzahl = push.titel.count("Winterschutz kontrollieren")
    await stelle(f"{termin.datum}T08:30:00+01:00")
    assert push.titel.count("Winterschutz kontrollieren") == anzahl + 1
    aktion = daten["data"]["actions"][0]["action"]
    hass.bus.async_fire("mobile_app_notification_action", {"action": aktion})
    await hass.async_block_till_done()
    assert termin.status == "erledigt"
    # Ein zweiter Druck und fremde Knöpfe stören nicht
    hass.bus.async_fire("mobile_app_notification_action", {"action": aktion})
    hass.bus.async_fire("mobile_app_notification_action", {"action": "ANDERES"})
    hass.bus.async_fire(
        "mobile_app_notification_action", {"action": "GARTENPLAN_MORGEN|gibtsnicht"}
    )
    await hass.async_block_till_done()


async def test_offenes_wird_nach_drei_tagen_erneut_gemeldet(hass, start, stelle, push):
    entry = await start("2027-01-02T10:00:00+01:00")
    termin = einer(entry.runtime_data, "werkzeug")
    titel = "Scheren schärfen, Vorrat auffüllen"
    await stelle(f"{termin.datum + timedelta(2)}T12:00:00+01:00")
    assert push.titel.count(titel) == 1
    await stelle(f"{termin.datum + timedelta(3)}T12:00:00+01:00")
    assert push.titel.count(titel) == 2


async def test_versaeumtes_verfaellt(hass, start, stelle, push):
    """Zwei Wochen nach dem Fenster wäre etwa ein Rebschnitt falsch."""
    entry = await start("2027-01-02T10:00:00+01:00")
    plan = entry.runtime_data
    termin = einer(plan, "reben_schnitt_1")
    assert termin.ende == date(2027, 3, 5)
    await stelle("2027-03-19T12:00:00+01:00")
    assert termin.status == "offen"
    await stelle("2027-03-20T12:00:00+01:00")
    assert termin.status == "verfallen"
    # Der nächste Winter ist schon eingeplant
    assert any(
        t.aufgabe == "reben_schnitt_1" and t.saison == 2028 for t in plan.termine.values()
    )


async def test_serie_rechnet_ab_dem_abhaken(hass, start, stelle, push):
    entry = await start("2027-06-01T10:00:00+02:00")
    plan = entry.runtime_data
    termin = einer(plan, "rosen_putzen")
    await stelle(f"{termin.datum + timedelta(9)}T12:00:00+02:00")
    plan.erledigen(termin.key)
    naechster = einer(plan, "rosen_putzen")
    abstand = (naechster.datum - plan.heute).days
    assert 11 <= abstand <= 17
    # Nie zwei offene Fällige derselben Serie
    await stelle("2027-08-15T12:00:00+02:00")
    offen = [t for t in plan.faellige() if t.aufgabe == "rosen_putzen"]
    assert len(offen) == 1


async def test_abgehakt_kommt_erst_naechstes_jahr_wieder(hass, start, stelle, push):
    """Auch vorzeitig Abgehaktes bleibt bis zur nächsten Saison weg."""
    entry = await start("2027-01-05T10:00:00+01:00")
    plan = entry.runtime_data
    fertig = ("rosen_schnitt", "herbsthimbeeren_schnitt", "kuebel_rein_1")
    for aufgabe in fertig:
        plan.erledigen(einer(plan, aufgabe).key)
    for wann in ("2027-03-28", "2027-07-01", "2027-12-31"):
        await stelle(f"{wann}T12:00:00+01:00")
        offen = [t for t in plan.termine.values() if t.offen and t.aufgabe in fertig]
        assert all(t.saison == 2028 for t in offen)
    assert not [titel for titel in push.titel if titel == "Rosen schneiden"]
    naechster = einer(plan, "rosen_schnitt")
    assert date(2028, 3, 15) <= naechster.datum <= date(2028, 4, 5)
    assert len([t for t in plan.termine.values() if t.aufgabe == "rosen_schnitt"]) == 2


async def test_folgeaufgabe(hass, start, stelle, messe, push):
    """Die zweite Behandlung richtet sich nach der ersten."""
    entry = await start("2027-01-10T10:00:00+01:00")
    plan = entry.runtime_data
    await stelle("2027-02-15T12:00:00+01:00")
    erste = einer(plan, "kraeusel_1")
    assert plan.faellig(erste)
    plan.erledigen(erste.key)
    zweite = einer(plan, "kraeusel_2")
    assert 14 <= (zweite.datum - plan.heute).days <= 21


async def test_verschieben_auslassen_zuruecknehmen(hass, start, push):
    entry = await start("2027-01-02T10:00:00+01:00")
    plan = entry.runtime_data
    termin = einer(plan, "werkzeug")
    plan.verschieben(termin.key, date(2027, 2, 14))
    assert (termin.datum, termin.fest) == (date(2027, 2, 14), True)
    plan.auslassen(termin.key)
    assert termin.status == "ausgelassen"
    with pytest.raises(ServiceValidationError):
        plan.verschieben(termin.key, date(2027, 2, 15))
    plan.zuruecknehmen(termin.key)
    assert termin.offen
    with pytest.raises(ServiceValidationError):
        plan.erledigen("gibtsnicht")


async def test_todo_liste(hass, start, stelle, push):
    entry = await start("2027-01-02T10:00:00+01:00")
    plan = entry.runtime_data
    liste = "todo.gartenplan_aufgaben"

    async def hole(status=None):
        antwort = await hass.services.async_call(
            "todo",
            "get_items",
            {"entity_id": liste, "status": status or ["needs_action", "completed"]},
            blocking=True,
            return_response=True,
        )
        return antwort[liste]["items"]

    assert await hole() == []
    termin = einer(plan, "winterschutz_kontrolle")
    await stelle(f"{termin.datum}T10:00:00+01:00")
    eintrag = next(i for i in await hole() if i["uid"] == termin.key)
    assert eintrag["due"] == termin.datum.isoformat()
    assert "Feige" in eintrag["description"]

    async def rufe(dienst, **daten):
        await hass.services.async_call(
            "todo", dienst, {"entity_id": liste, **daten}, blocking=True
        )

    await rufe("update_item", item=termin.key, status="completed")
    assert termin.status == "erledigt"
    assert termin.key in [i["uid"] for i in await hole(["completed"])]
    await rufe("update_item", item=termin.key, status="needs_action")
    assert termin.offen
    await rufe("update_item", item=termin.key, due_date="2027-01-25")
    assert termin.datum == date(2027, 1, 25)

    await rufe("add_item", item="Rasenkante stechen", description="Vorne am Weg")
    eigener = next(i for i in await hole() if i["summary"] == "Rasenkante stechen")
    await rufe("update_item", item=eigener["uid"], rename="Rasenkante hinten")
    assert plan.termine[eigener["uid"]].titel == "Rasenkante hinten"
    # Eigene Einträge überstehen einen Neustart und verfallen nicht
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    plan = entry.runtime_data
    assert plan.termine[eigener["uid"]].titel == "Rasenkante hinten"
    await rufe("remove_item", item=eigener["uid"])
    assert eigener["uid"] not in plan.termine


async def test_kalender_und_sensoren(hass, start, stelle, push):
    entry = await start("2027-01-02T10:00:00+01:00")
    antwort = await hass.services.async_call(
        "calendar",
        "get_events",
        {
            "entity_id": "calendar.gartenplan_kalender",
            "start_date_time": "2027-03-01 00:00:00",
            "end_date_time": "2027-04-01 00:00:00",
        },
        blocking=True,
        return_response=True,
    )
    ereignisse = antwort["calendar.gartenplan_kalender"]["events"]
    assert len(ereignisse) >= 10
    assert "Rosen schneiden" in [e["summary"] for e in ereignisse]
    assert hass.states.get("sensor.gartenplan_fallige_aufgaben").state == "0"
    naechste = hass.states.get("sensor.gartenplan_nachste_aufgabe")
    assert naechste.attributes["datum"] > "2027-01-02"
    termin = einer(entry.runtime_data, "winterschutz_kontrolle")
    await stelle(f"{termin.datum}T09:00:00+01:00")
    assert int(hass.states.get("sensor.gartenplan_fallige_aufgaben").state) >= 1


async def test_ohne_ziel_meldung_in_home_assistant(hass, start, stelle):
    entry = await start("2027-01-02T10:00:00+01:00", optionen={"ziele": []})
    termin = einer(entry.runtime_data, "winterschutz_kontrolle")
    await stelle(f"{termin.datum}T08:30:00+01:00")
    meldungen = hass.data["persistent_notification"]
    assert f"{DOMAIN}-{termin.key}" in meldungen
    entry.runtime_data.erledigen(termin.key)
    await hass.async_block_till_done()
    assert f"{DOMAIN}-{termin.key}" not in meldungen


async def test_entfernen(hass, start, hass_storage):
    entry = await start("2027-01-02T10:00:00+01:00")
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert DOMAIN in hass_storage
    assert await hass.config_entries.async_remove(entry.entry_id)
    assert DOMAIN not in hass_storage
