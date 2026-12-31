"""Einrichtung und Einstellungen."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntityFilterSelectorConfig,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TimeSelector,
)
from homeassistant.util import dt as dt_util
import voluptuous as vol

from .const import (
    CONF_HOLIDAYS,
    CONF_INDOORS,
    CONF_MAX,
    CONF_MINUTES,
    CONF_OUTDOOR,
    CONF_PANEL,
    CONF_PREVIEW,
    CONF_REMIND,
    CONF_REST,
    CONF_SHELTER,
    CONF_TARGETS,
    CONF_TIME,
    CONF_WEATHER,
    DEFAULTS,
    DOMAIN,
    NAME,
)
from .katalog import lade_datei
from .notifier import Meldung, async_melde, available_targets

CONF_TEST = "test"
# Eukalyptus und Hanfpalme bleiben meist draußen
HART = ("eukalyptus", "hanfpalme")
WINTER = (11, 12, 1, 2, 3)

_TEMPERATUR = EntitySelector(
    EntitySelectorConfig(
        filter=EntityFilterSelectorConfig(domain="sensor", device_class="temperature")
    )
)
_WETTER = EntitySelector(EntitySelectorConfig(domain="weather"))


def _zahl(low: int, high: int, einheit: str | None = None) -> NumberSelector:
    config = NumberSelectorConfig(min=low, max=high, step=1, mode=NumberSelectorMode.BOX)
    if einheit:
        config["unit_of_measurement"] = einheit
    return NumberSelector(config)


SENSOREN = {
    vol.Optional(CONF_OUTDOOR): _TEMPERATUR,
    vol.Optional(CONF_WEATHER): _WETTER,
    vol.Optional(CONF_SHELTER): _TEMPERATUR,
}


def _ziele(hass: HomeAssistant, gewaehlt: list[str]) -> SelectSelector:
    ziele = dict(available_targets(hass))
    for wert in gewaehlt:
        # Ein zurzeit fehlendes Ziel soll beim Speichern nicht verloren gehen
        ziele.setdefault(wert, wert.split(":", 1)[-1])
    return SelectSelector(
        SelectSelectorConfig(
            options=[SelectOptionDict(value=k, label=v) for k, v in ziele.items()],
            multiple=True,
            mode=SelectSelectorMode.DROPDOWN,
        )
    )


class GartenplanConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ersteinrichtung in zwei Schritten."""

    VERSION = 1

    def __init__(self) -> None:
        """Noch nichts eingegeben."""
        self._optionen: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> GartenplanOptionsFlow:
        """Einstellungen später ändern."""
        return GartenplanOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Sensoren und Erinnerung."""
        if user_input is not None:
            self._optionen = user_input
            return await self.async_step_toepfe()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    **SENSOREN,
                    vol.Optional(CONF_TARGETS, default=[]): _ziele(self.hass, []),
                    vol.Required(CONF_TIME, default=DEFAULTS[CONF_TIME]): TimeSelector(),
                }
            ),
        )

    async def async_step_toepfe(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Welche Töpfe gerade im Winterquartier stehen."""
        if user_input is not None:
            return self.async_create_entry(
                title=NAME, data=user_input, options=self._optionen
            )
        datei = await self.hass.async_add_executor_job(lade_datei)
        toepfe = {k: v["name"] for k, v in datei["pflanzen"].items() if v.get("umzug")}
        winter = dt_util.now().month in WINTER
        return self.async_show_form(
            step_id="toepfe",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_INDOORS,
                        default=[k for k in toepfe if winter and k not in HART],
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SelectOptionDict(value=k, label=v)
                                for k, v in toepfe.items()
                            ],
                            multiple=True,
                            mode=SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
        )


class GartenplanOptionsFlow(OptionsFlow):
    """Alles außer Pflanzen und Aufgaben, die ändert man in der Seitenleiste."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Bereich wählen."""
        return self.async_show_menu(
            step_id="init",
            menu_options=["temperatur", "erinnerung", "verteilung", "anzeige"],
        )

    def _speichern(
        self, namen: tuple[str, ...], werte: dict[str, Any]
    ) -> ConfigFlowResult:
        """Leere Felder entfernen, den Rest unverändert lassen."""
        rest = {k: v for k, v in self.config_entry.options.items() if k not in namen}
        return self.async_create_entry(
            data={**rest, **{k: werte[k] for k in namen if k in werte}}
        )

    def _formular(self, schritt: str, felder: dict[Any, Any]) -> ConfigFlowResult:
        return self.async_show_form(
            step_id=schritt,
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(felder), {**DEFAULTS, **self.config_entry.options}
            ),
        )

    async def async_step_temperatur(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Sensoren und Wetter."""
        if user_input is not None:
            return self._speichern((CONF_OUTDOOR, CONF_WEATHER, CONF_SHELTER), user_input)
        return self._formular("temperatur", SENSOREN)

    async def async_step_erinnerung(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ziele, Uhrzeit und Wiederholung."""
        if user_input is not None:
            if user_input.pop(CONF_TEST):
                await async_melde(
                    self.hass,
                    user_input.get(CONF_TARGETS, []),
                    [
                        Meldung(
                            "test", NAME, "Testnachricht: Die Erinnerung funktioniert."
                        )
                    ],
                )
            return self._speichern((CONF_TARGETS, CONF_TIME, CONF_REMIND), user_input)
        ziele = self.config_entry.options.get(CONF_TARGETS, [])
        return self._formular(
            "erinnerung",
            {
                vol.Optional(CONF_TARGETS): _ziele(self.hass, ziele),
                vol.Required(CONF_TIME): TimeSelector(),
                vol.Required(CONF_REMIND): _zahl(0, 30, "Tage"),
                vol.Required(CONF_TEST, default=False): BooleanSelector(),
            },
        )

    async def async_step_verteilung(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Wie viel an welchem Tag."""
        if user_input is not None:
            return self._speichern(
                (CONF_MAX, CONF_MINUTES, CONF_REST, CONF_HOLIDAYS),
                {
                    **user_input,
                    CONF_MAX: int(user_input[CONF_MAX]),
                    CONF_MINUTES: int(user_input[CONF_MINUTES]),
                },
            )
        return self._formular(
            "verteilung",
            {
                vol.Required(CONF_MAX): _zahl(1, 10),
                vol.Required(CONF_MINUTES): _zahl(10, 480, "min"),
                vol.Optional(CONF_REST): SelectSelector(
                    SelectSelectorConfig(
                        options=[str(tag) for tag in range(7)],
                        multiple=True,
                        translation_key="wochentag",
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required(CONF_HOLIDAYS): BooleanSelector(),
            },
        )

    async def async_step_anzeige(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Seitenleiste und Vorschau in der Liste."""
        if user_input is not None:
            return self._speichern(
                (CONF_PREVIEW, CONF_PANEL),
                {**user_input, CONF_PREVIEW: int(user_input[CONF_PREVIEW])},
            )
        return self._formular(
            "anzeige",
            {
                vol.Required(CONF_PREVIEW): _zahl(0, 60, "Tage"),
                vol.Required(CONF_PANEL): BooleanSelector(),
            },
        )
