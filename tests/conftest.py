"""Gemeinsames für die Tests."""

from datetime import timedelta

from homeassistant.core import SupportsResponse
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

DOMAIN = "gartenplan"
AUSSEN = "sensor.aussen"
QUARTIER = "sensor.garage"
WETTER = "weather.zuhause"
HANDY = "service:mobile_app_handy"
DRINNEN = [
    "oleander",
    "oleander_popcorn",
    "bougainvillea",
    "washingtonia",
    "olive",
    "dattelpalme",
    "zitrone",
    "limette",
    "palmfarn",
]


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    """Eigene Integration laden."""


@pytest.fixture(autouse=True)
async def _zeitzone(hass):
    await hass.config.async_set_time_zone("Europe/Berlin")


@pytest.fixture
def push(hass):
    """Nachrichten an das Handy, ohne die Befehle zum Aufräumen."""
    rufe = async_mock_service(hass, "notify", "mobile_app_handy")

    class Push:
        @property
        def alle(self):
            return [r.data for r in rufe if r.data["message"] != "clear_notification"]

        @property
        def weg(self):
            return [
                r.data["data"]["tag"]
                for r in rufe
                if r.data["message"] == "clear_notification"
            ]

        @property
        def titel(self):
            return [daten["title"] for daten in self.alle]

    return Push()


@pytest.fixture
def wetter(hass):
    """Wetter mit einstellbarer stündlicher Vorhersage."""
    werte = {"tief": 10.0, "hoch": 15.0}

    async def vorhersage(call):
        jetzt = dt_util.now()
        zeilen = [
            {
                "datetime": (jetzt + timedelta(hours=n)).isoformat(),
                "temperature": werte["tief"] if n == 20 else werte["hoch"],
            }
            for n in range(72)
        ]
        return {call.data["entity_id"]: {"forecast": zeilen}}

    hass.services.async_register(
        "weather",
        "get_forecasts",
        vorhersage,
        supports_response=SupportsResponse.ONLY,
    )
    hass.states.async_set(WETTER, "sunny", {"supported_features": 3})
    return werte


@pytest.fixture
def start(hass, freezer):
    """Integration zu einem bestimmten Zeitpunkt einrichten."""

    async def _start(wann, *, drinnen=(), optionen=None):
        freezer.move_to(dt_util.as_utc(dt_util.parse_datetime(wann)))
        assert await async_setup_component(hass, "http", {})
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="Gartenplan",
            data={"start_drinnen": list(drinnen)},
            options={"ziele": [HANDY], **(optionen or {})},
        )
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        return entry

    return _start


@pytest.fixture
def stelle(hass, freezer):
    """Uhr weiterdrehen, dabei alle Zeitgeber auslösen."""

    async def _stelle(wann):
        ziel = dt_util.as_utc(dt_util.parse_datetime(wann))
        jetzt = dt_util.utcnow()
        while jetzt < ziel:
            lokal = dt_util.as_local(jetzt)
            halt = [
                lokal.replace(hour=h, minute=0, second=s, microsecond=0)
                for h, s in ((0, 10), (8, 0), (9, 5))
            ]
            halt += [zeit + timedelta(days=1) for zeit in halt]
            jetzt = min([dt_util.as_utc(z) for z in halt if z > lokal] + [ziel])
            freezer.move_to(jetzt)
            async_fire_time_changed(hass, jetzt)
            await hass.async_block_till_done()

    return _stelle


@pytest.fixture
def messe(hass):
    """Messwert setzen."""

    async def _messe(wert, entity=AUSSEN):
        hass.states.async_set(entity, str(wert), {"unit_of_measurement": "°C"})
        await hass.async_block_till_done()

    return _messe
