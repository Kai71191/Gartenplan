"""Einrichtung, Einstellungen und Verbindung zur Karte."""

import json
from pathlib import Path

from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType

from .conftest import AUSSEN, DOMAIN, DRINNEN, HANDY


async def test_einrichtung(hass, freezer, push):
    freezer.move_to("2027-01-05T10:00:00+01:00")
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert flow["step_id"] == "user"
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"],
        {"aussensensor": AUSSEN, "ziele": [HANDY], "push_uhrzeit": "07:30:00"},
    )
    assert flow["step_id"] == "toepfe"
    # Im Winter sind die empfindlichen Töpfe vorausgewählt
    vorgabe = next(iter(flow["data_schema"].schema)).default()
    assert sorted(vorgabe) == sorted(DRINNEN)
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"start_drinnen": ["olive"]}
    )
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    entry = flow["result"]
    assert entry.runtime_data.drinnen == {"olive"}
    assert entry.runtime_data.push_uhrzeit.minute == 30


async def test_einstellungen(hass, start, push):
    entry = await start("2027-01-02T10:00:00+01:00")

    async def aendere(schritt, werte):
        flow = await hass.config_entries.options.async_init(entry.entry_id)
        flow = await hass.config_entries.options.async_configure(
            flow["flow_id"], {"next_step_id": schritt}
        )
        assert flow["type"] is FlowResultType.FORM
        flow = await hass.config_entries.options.async_configure(flow["flow_id"], werte)
        assert flow["type"] is FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()

    await aendere("temperatur", {"aussensensor": AUSSEN})
    assert entry.options["aussensensor"] == AUSSEN
    # Ein geleertes Feld ist wirklich weg
    await aendere("temperatur", {})
    assert "aussensensor" not in entry.options

    await aendere(
        "erinnerung",
        {"ziele": [HANDY], "push_uhrzeit": "09:00:00", "erinnern_tage": 0, "test": True},
    )
    assert "Testnachricht" in push.alle[0]["message"]
    assert "test" not in entry.options

    await aendere(
        "verteilung",
        {
            "max_pro_tag": 1,
            "max_minuten_werktag": 45,
            "ruhetage": ["5", "6"],
            "feiertage_frei": True,
        },
    )
    plan = entry.runtime_data
    tage = [
        t.datum
        for t in plan.termine.values()
        if t.offen and not plan.aufgabe(t).ausloeser
    ]
    # Nur in vollen Zeitfenstern darf es ausnahmsweise eine mehr sein
    assert len(tage) - len(set(tage)) <= 3
    assert not [tag for tag in tage if tag.weekday() >= 5]

    await aendere("anzeige", {"vorschau_tage": 7, "seitenleiste": False})
    assert "gartenplan" not in hass.data["frontend_panels"]
    assert entry.runtime_data.kommende(7)


async def test_karte(
    hass, start, hass_ws_client, hass_access_token, hass_admin_user, push
):
    entry = await start("2027-01-02T10:00:00+01:00")
    # Der vorbereitete Zugang ist zur gestellten Uhrzeit abgelaufen
    zugang = next(iter(hass_admin_user.refresh_tokens.values()))
    client = await hass_ws_client(hass, hass.auth.async_create_access_token(zugang))

    async def rufe(typ, **daten):
        await client.send_json_auto_id({"type": f"{DOMAIN}/{typ}", **daten})
        return await client.receive_json()

    async def plan():
        await client.send_json_auto_id({"type": f"{DOMAIN}/subscribe"})
        nummer = None
        while True:
            msg = await client.receive_json()
            if msg["type"] == "result":
                nummer = msg["id"]
            elif msg["id"] == nummer:
                await client.send_json_auto_id(
                    {"type": "unsubscribe_events", "subscription": nummer}
                )
                assert (await client.receive_json())["success"]
                return msg["event"]

    daten = await plan()
    glen = daten["pflanzen"]["h_glen_ample"]
    assert glen["name"] == "Sommerhimbeere 'Glen Ample'"
    assert "Vorjahr" in glen["info"]
    assert daten["pflanzen"]["apfel"]["gruppe"] == "obst"
    termin = next(t for t in daten["termine"] if t["aufgabe"] == "werkzeug")

    assert (await rufe("termin", key=termin["key"], aktion="erledigt"))["success"]
    assert entry.runtime_data.termine[termin["key"]].status == "erledigt"
    assert (await rufe("termin", key=termin["key"], aktion="zurueck"))["success"]
    assert not (await rufe("termin", key="x", aktion="erledigt"))["success"]
    assert not (await rufe("termin", key=termin["key"], aktion="verschieben"))["success"]
    assert (await rufe("umstellen", pflanze="olive", ort="haus"))["success"]
    assert "olive" in entry.runtime_data.drinnen
    assert "olive" not in entry.runtime_data.im_quartier
    assert (await rufe("umstellen", pflanze="olive", ort="quartier"))["success"]
    assert "olive" in entry.runtime_data.im_quartier
    assert (await rufe("notiz", titel="Zaun streichen", datum="2027-05-04"))["success"]

    # Mitgelieferte Aufgabe ändern: nur sie wird neu geplant
    vorher = {k: t.datum for k, t in entry.runtime_data.termine.items()}
    antwort = await rufe(
        "aufgabe", aufgabe="kuebel_rein_1", felder={"ausloeser": {"nacht_unter": 9}}
    )
    assert antwort["success"], antwort
    await hass.async_block_till_done()
    aufgabe = entry.runtime_data.katalog.aufgaben["kuebel_rein_1"]
    assert aufgabe.ausloeser == {"nacht_unter": 9}
    assert aufgabe.setzt == "drinnen"
    assert aufgabe.geaendert
    nachher = {k: t.datum for k, t in entry.runtime_data.termine.items()}
    assert nachher == vorher
    antwort = await rufe("aufgabe_weg", aufgabe="kuebel_rein_1", art="original")
    assert antwort["success"]
    await hass.async_block_till_done()
    aufgabe = entry.runtime_data.katalog.aufgaben["kuebel_rein_1"]
    assert aufgabe.ausloeser == {"nacht_unter": 7}

    # Mitgelieferte Aufgabe löschen, auch über ein Neuladen hinweg, und zurückholen
    def termine(aufgabe):
        return [t for t in entry.runtime_data.termine.values() if t.aufgabe == aufgabe]

    await rufe("aufgabe", aufgabe="rosen_schnitt", felder={"dauer": 40})
    await hass.async_block_till_done()
    assert termine("rosen_schnitt")
    assert (await rufe("aufgabe_weg", aufgabe="rosen_schnitt"))["success"]
    await hass.async_block_till_done()
    assert termine("rosen_schnitt") == []
    daten = await plan()
    assert daten["aufgaben"]["rosen_schnitt"]["geloescht"]
    assert not daten["aufgaben"]["rosen_putzen"]["geloescht"]
    antwort = await rufe("aufgabe_weg", aufgabe="rosen_schnitt", art="zurueckholen")
    assert antwort["success"]
    await hass.async_block_till_done()
    assert len(termine("rosen_schnitt")) == 1
    # Die frühere Änderung ist noch da
    assert entry.runtime_data.katalog.aufgaben["rosen_schnitt"].dauer == 40
    # Eine gelöschte Serie verschwindet komplett
    assert (await rufe("aufgabe_weg", aufgabe="winterquartier_giessen"))["success"]
    await hass.async_block_till_done()
    assert termine("winterquartier_giessen") == []
    assert not (await rufe("aufgabe_weg", aufgabe="gibtsnicht"))["success"]

    # Einmaligen Eintrag bearbeiten
    antwort = await rufe("notiz", titel="Hecke messen", datum="2027-05-04")
    notiz = antwort["result"]["key"]
    antwort = await rufe(
        "notiz", key=notiz, titel="Hecke neu messen", datum="2027-05-09", wie="Maßband"
    )
    assert antwort["success"]
    eintrag = entry.runtime_data.termine[notiz]
    assert (eintrag.titel, eintrag.wie) == ("Hecke neu messen", "Maßband")
    assert eintrag.datum.isoformat() == "2027-05-09"

    # Eigene Aufgabe
    felder = {
        "titel": "Rasen düngen",
        "gruppe": "technik",
        "von": "04-01",
        "bis": "04-20",
        "alle_tage": 0,
    }
    antwort = await rufe("aufgabe", felder=felder)
    assert antwort["success"], antwort
    await hass.async_block_till_done()
    key = antwort["result"]["id"]
    neu = [t for t in entry.runtime_data.termine.values() if t.aufgabe == key]
    assert len(neu) == 1
    assert neu[0].datum.month == 4
    assert not (await rufe("aufgabe", felder={**felder, "von": "02-30"}))["success"]
    assert not (await rufe("aufgabe", felder={"titel": "X"}))["success"]
    assert (await rufe("aufgabe_weg", aufgabe=key))["success"]
    await hass.async_block_till_done()
    assert not [t for t in entry.runtime_data.termine.values() if t.aufgabe == key]

    # Eigene Pflanze, die im Winter umzieht
    antwort = await rufe(
        "pflanze",
        felder={
            "name": "Wandelröschen",
            "gruppe": "topf",
            "topf": True,
            "rein": 5,
            "raus": 7,
        },
    )
    await hass.async_block_till_done()
    key = antwort["result"]["id"]
    assert f"{key}_rein" in entry.runtime_data.katalog.aufgaben
    # Auch der automatisch entstandene Umzug lässt sich löschen
    assert (await rufe("aufgabe_weg", aufgabe=f"{key}_rein"))["success"]
    await hass.async_block_till_done()
    assert termine(f"{key}_rein") == []
    assert termine(f"{key}_raus")
    schalter = "switch.gartenplan_wandelroschen_im_winterquartier"
    assert hass.states.get(schalter).state == "off"
    assert (await rufe("pflanze_weg", pflanze=key))["success"]
    await hass.async_block_till_done()
    assert hass.states.get(schalter) is None

    # Mitgelieferte Pflanze abwählen und zurückholen
    assert (await rufe("pflanze_weg", pflanze="apfel"))["success"]
    await hass.async_block_till_done()
    aktuell = entry.runtime_data
    assert "apfel" not in aktuell.katalog.pflanzen
    assert not [t for t in aktuell.termine.values() if t.aufgabe == "apfel_schnitt"]
    assert (await plan())["abgewaehlt"] == {"apfel": "Apfelbaum 'Gravensteiner'"}
    assert (await rufe("pflanze_weg", pflanze="apfel", zurueck=True))["success"]
    await hass.async_block_till_done()
    aktuell = entry.runtime_data
    assert [t for t in aktuell.termine.values() if t.aufgabe == "apfel_schnitt"]
    # Die Notiz hat alles überstanden
    assert [t for t in aktuell.termine.values() if t.titel == "Zaun streichen"]


async def test_texte_vollstaendig():
    """Jede Einstellung hat eine Beschriftung."""
    ordner = Path(__file__).parent.parent / "custom_components" / DOMAIN
    de = json.loads((ordner / "translations" / "de.json").read_text("utf-8"))
    en = json.loads((ordner / "translations" / "en.json").read_text("utf-8"))
    assert de == en
    assert set(de["options"]["step"]["init"]["menu_options"]) == {
        "temperatur",
        "erinnerung",
        "verteilung",
        "anzeige",
    }
