"""Winterquartier, Frost, Hitze und Vorhersage."""

from datetime import date, timedelta

from .conftest import AUSSEN, DRINNEN, QUARTIER, WETTER
from .test_ablauf import einer

SENSOREN = {"aussensensor": AUSSEN}


async def test_einraeumen_nach_stufen(hass, start, stelle, messe, push):
    await messe(15)
    entry = await start("2027-09-20T12:00:00+02:00", optionen=SENSOREN)
    plan = entry.runtime_data
    assert plan.drinnen == set()
    await messe(7.5)
    assert push.titel == []
    # Limette und Bougainvillea bei 7 Grad, sofort als dringende Nachricht
    await messe(7)
    assert push.titel == ["Limette und Bougainvillea ins Winterquartier"]
    assert "Draußen sind es 7 °C" in push.alle[0]["message"]
    assert push.alle[0]["data"]["push"] == {"interruption-level": "time-sensitive"}
    plan.erledigen(einer(plan, "kuebel_rein_1").key)
    assert plan.drinnen == {"limette", "bougainvillea"}
    assert (
        hass.states.get("switch.gartenplan_limettenstamm_im_winterquartier").state == "on"
    )

    # Oleander erst bei −3 Grad, vorher sind Zitrone und Palmen dran
    await stelle("2027-10-30T12:00:00+02:00")
    await messe(-3)
    faellig = {t.aufgabe for t in plan.faellige() if plan.eilig(t)}
    assert {"kuebel_rein_2", "kuebel_rein_3", "bewaesserung_winterfest"} <= faellig
    assert "kuebel_rein_4" not in faellig


async def test_ohne_sensor_kommt_das_spaeteste_datum(hass, start, stelle, push):
    entry = await start("2027-10-01T12:00:00+02:00")
    plan = entry.runtime_data
    termin = einer(plan, "kuebel_rein_2")
    assert termin.datum == date(2027, 11, 15)
    await stelle("2027-11-15T09:00:00+01:00")
    assert plan.faellig(termin)
    # Ereignisse ohne spätestes Datum bleiben aus
    assert not [t for t in plan.termine.values() if t.aufgabe == "strenger_frost"]


async def test_vorhersage_warnt_vorher(hass, start, stelle, messe, wetter, push):
    await messe(9)
    entry = await start(
        "2027-10-10T12:00:00+02:00", optionen={**SENSOREN, "wetter": WETTER}
    )
    plan = entry.runtime_data
    assert plan.tief == 10
    wetter["tief"] = 1.5
    await stelle("2027-10-11T08:01:00+02:00")
    titel = "Zitrone, Palmen und Palmfarn ins Winterquartier"
    assert titel in push.titel
    text = next(d["message"] for d in push.alle if d["title"] == titel)
    assert "Vorhersage: 1,5 °C am Dienstag gegen 4 Uhr." in text
    assert "Kanarische Dattelpalme" in text


async def test_nachts_keine_nachricht(hass, start, stelle, messe, push):
    await messe(10)
    await start("2027-10-10T12:00:00+02:00", optionen=SENSOREN)
    await stelle("2027-10-11T03:00:00+02:00")
    await messe(1)
    assert push.titel == []
    await stelle("2027-10-11T08:01:00+02:00")
    assert "Zitrone, Palmen und Palmfarn ins Winterquartier" in push.titel


async def test_ausraeumen_nach_sieben_naechten(hass, start, stelle, messe, push):
    await messe(4)
    entry = await start("2027-04-01T12:00:00+02:00", drinnen=DRINNEN, optionen=SENSOREN)
    plan = entry.runtime_data
    termin = einer(plan, "kuebel_raus_2")
    assert termin.datum == date(2027, 4, 30)
    tag = date(2027, 4, 2)
    for nummer in range(7):
        assert not termin.ausgeloest, nummer
        await stelle(f"{tag}T05:00:00+02:00")
        await messe(3 + nummer / 10)
        await stelle(f"{tag}T14:00:00+02:00")
        await messe(12)
        tag += timedelta(1)
    assert termin.ausgeloest
    assert termin.grund == "7 Nächte in Folge wärmer als 2 °C."
    plan.erledigen(termin.key)
    assert "olive" not in plan.drinnen
    assert "zitrone" in plan.drinnen
    # Zurücknehmen stellt genau diese Töpfe wieder hinein
    plan.zuruecknehmen(termin.key)
    assert {"olive", "oleander", "oleander_popcorn"} <= plan.drinnen


async def test_kalte_nacht_unterbricht(hass, start, stelle, messe, push):
    await messe(4)
    entry = await start("2027-04-01T12:00:00+02:00", drinnen=DRINNEN, optionen=SENSOREN)
    plan = entry.runtime_data
    termin = einer(plan, "kuebel_raus_2")
    for nummer in range(9):
        tag = date(2027, 4, 2) + timedelta(nummer)
        await stelle(f"{tag}T05:00:00+02:00")
        await messe(1 if nummer == 4 else 5)
        await stelle(f"{tag}T14:00:00+02:00")
    assert not termin.ausgeloest


async def test_schnitt_wartet_auf_mildes_wetter(hass, start, stelle, messe, wetter, push):
    """Bei Frost wird nicht geschnitten, danach kommt nicht alles auf einmal."""
    await messe(-4)
    wetter.update(tief=-5, hoch=0)
    entry = await start(
        "2027-02-01T12:00:00+01:00", optionen={**SENSOREN, "wetter": WETTER}
    )
    plan = entry.runtime_data
    await stelle("2027-02-15T09:00:00+01:00")
    schnitt = {
        t.key
        for t in plan.termine.values()
        if t.offen and plan.aufgabe(t) and plan.aufgabe(t).frostfrei and t.saison == 2027
    }
    assert not [t for t in plan.faellige() if t.key in schnitt]
    assert "Herbsthimbeeren bodennah abschneiden" not in push.titel
    assert any(plan.wartet(t) for t in plan.termine.values())

    wetter.update(tief=2, hoch=8)
    await messe(4)
    for nummer in range(16, 27):
        vorher = len(push.titel)
        await stelle(f"2027-02-{nummer}T09:00:00+01:00")
        assert len(push.titel) - vorher <= 3
        for termin in plan.faellige():
            plan.erledigen(termin.key)
    assert "Herbsthimbeeren bodennah abschneiden" in push.titel
    assert "Reben schneiden, Teil 1" in push.titel


async def test_schalter_nimmt_aufgabe_weg(hass, start, stelle, messe, push):
    """Von Hand eingeräumt, dann fragt niemand mehr."""
    await messe(10)
    entry = await start("2027-10-10T12:00:00+02:00", optionen=SENSOREN)
    plan = entry.runtime_data
    await messe(1)
    termin = einer(plan, "kuebel_rein_2")
    assert plan.faellig(termin)
    for name in (
        "zitronenstammchen",
        "washingtonia_robusta",
        "kanarische_dattelpalme",
        "japanischer_palmfarn",
    ):
        await hass.services.async_call(
            "switch",
            "turn_on",
            {"entity_id": f"switch.gartenplan_{name}_im_winterquartier"},
            blocking=True,
        )
    assert termin.status == "erledigt"


async def test_winterquartier_zu_kalt(hass, start, stelle, messe, push):
    await messe(2)
    await messe(8, QUARTIER)
    entry = await start(
        "2027-01-05T12:00:00+01:00",
        drinnen=DRINNEN,
        optionen={**SENSOREN, "quartiersensor": QUARTIER},
    )
    plan = entry.runtime_data
    warnung = "binary_sensor.gartenplan_winterquartier_zu_kalt"
    assert hass.states.get(warnung).state == "off"
    # Die Limette überwintert im Haus und löst deshalb nichts aus
    await messe(5.5, QUARTIER)
    assert hass.states.get(warnung).state == "off"
    await messe(3, QUARTIER)
    assert hass.states.get(warnung).attributes["pflanzen"] == ["Bougainvillea"]
    assert push.titel == ["Winterquartier wird zu kalt"]
    assert "Im Winterquartier sind es 3 °C" in push.alle[0]["message"]
    assert "Oleander" not in push.alle[0]["message"]
    # Abgehakt, am nächsten kalten Tag kommt die Warnung wieder
    plan.erledigen(einer(plan, "quartier_kalt").key)
    await messe(1, QUARTIER)
    assert len(push.titel) == 1
    assert "Zitronenstämmchen" in hass.states.get(warnung).attributes["pflanzen"]
    await stelle("2027-01-06T08:01:00+01:00")
    assert push.titel.count("Winterquartier wird zu kalt") == 2
    # Doch in der Garage gelandet, dann zählt auch die Limette
    plan.umstellen("limette", True, haus=False)
    await messe(5, QUARTIER)
    assert "Limettenstamm" in hass.states.get(warnung).attributes["pflanzen"]
    await messe(9, QUARTIER)
    assert hass.states.get(warnung).state == "off"
    assert not [t for t in plan.faellige() if t.aufgabe == "quartier_kalt"]


async def test_winterquartier_ohne_sensor(hass, start, messe, push):
    await messe(2)
    await start("2027-01-05T12:00:00+01:00", drinnen=DRINNEN, optionen=SENSOREN)
    await messe(-5)
    text = next(
        d["message"] for d in push.alle if d["title"] == "Winterquartier wird zu kalt"
    )
    assert "Thermometer" in text
    assert "Oleander" not in text


async def test_hitze_macht_pause(hass, start, stelle, messe, push):
    await messe(20)
    entry = await start("2027-07-01T12:00:00+02:00", optionen=SENSOREN)
    plan = entry.runtime_data
    await messe(31)
    termin = einer(plan, "hitze")
    plan.erledigen(termin.key)
    await stelle("2027-07-04T15:00:00+02:00")
    await messe(33)
    assert len([t for t in plan.termine.values() if t.aufgabe == "hitze"]) == 1
    await stelle("2027-07-05T15:00:00+02:00")
    await messe(34)
    assert len([t for t in plan.termine.values() if t.aufgabe == "hitze"]) == 2


async def test_sensor_ausfall(hass, start, stelle, messe, push):
    await messe(10)
    entry = await start("2027-10-10T12:00:00+02:00", optionen=SENSOREN)
    hass.states.async_set(AUSSEN, "unavailable")
    await hass.async_block_till_done()
    assert entry.runtime_data.aussen is None
    hass.states.async_set(AUSSEN, "35.6", {"unit_of_measurement": "°F"})
    await hass.async_block_till_done()
    assert round(entry.runtime_data.aussen, 1) == 2.0
