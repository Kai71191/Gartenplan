"""Gartenplan: Pflegeaufgaben übers Jahr, verteilt und nach Temperatur."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .const import (
    ACTION_PREFIX,
    CONF_PANEL,
    DOMAIN,
    LOGGER,
    NAME,
    PANEL_URL,
    SIGNAL_UPDATE,
    STORAGE_VERSION,
)
from .manager import Gartenplan, GartenplanEntry
from .websocket import BEFEHLE

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = (
    Platform.BINARY_SENSOR,
    Platform.CALENDAR,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TODO,
)
SCRIPT_URL = f"/{DOMAIN}_static/karte.js"


async def _async_script_url(hass: HomeAssistant) -> str:
    """Adresse mit Version, damit Browser nach einem Update neu laden."""
    return f"{SCRIPT_URL}?v={(await async_get_integration(hass, DOMAIN)).version}"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Karte, Schnittstelle und Knöpfe der Nachrichten bereitstellen."""
    script = Path(__file__).parent / "frontend" / "karte.js"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(SCRIPT_URL, str(script), False)]
    )
    frontend.add_extra_js_url(hass, await _async_script_url(hass))
    for befehl in BEFEHLE:
        websocket_api.async_register_command(hass, befehl)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: GartenplanEntry) -> bool:
    """Integration starten."""
    plan = Gartenplan(hass, entry)
    await plan.async_start()
    entry.runtime_data = plan
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await _async_seitenleiste(hass, entry)
    entry.async_on_unload(entry.add_update_listener(_async_neu_laden))

    @callback
    def _knopf(event: Event) -> None:
        """Erledigt, Morgen oder In 3 Tagen aus der Nachricht."""
        art, _, key = str(event.data.get("action", "")).partition("|")
        if not art.startswith(f"{ACTION_PREFIX}_"):
            return
        try:
            if art == f"{ACTION_PREFIX}_ERLEDIGT":
                plan.erledigen(key)
            else:
                tage = 1 if art == f"{ACTION_PREFIX}_MORGEN" else 3
                plan.verschieben(key, plan.heute + timedelta(days=tage))
        except ServiceValidationError as err:
            LOGGER.info("Knopf in der Nachricht ohne Wirkung: %s", err)

    entry.async_on_unload(hass.bus.async_listen("mobile_app_notification_action", _knopf))
    async_dispatcher_send(hass, SIGNAL_UPDATE, plan)
    return True


async def _async_neu_laden(hass: HomeAssistant, entry: GartenplanEntry) -> None:
    """Geänderte Einstellungen übernehmen."""
    await hass.config_entries.async_reload(entry.entry_id)


async def _async_seitenleiste(hass: HomeAssistant, entry: GartenplanEntry) -> None:
    gewollt = entry.options.get(CONF_PANEL, True)
    vorhanden = PANEL_URL in hass.data.get(frontend.DATA_PANELS, {})
    if gewollt and not vorhanden:
        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=PANEL_URL,
            webcomponent_name="gartenplan-panel",
            sidebar_title=NAME,
            sidebar_icon="mdi:sprout",
            module_url=await _async_script_url(hass),
        )
    elif vorhanden and not gewollt:
        frontend.async_remove_panel(hass, PANEL_URL)


async def async_unload_entry(hass: HomeAssistant, entry: GartenplanEntry) -> bool:
    """Integration beenden, die Seitenleiste bleibt beim Neuladen stehen."""
    if entladen := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_stop()
        if entry.disabled_by:
            frontend.async_remove_panel(hass, PANEL_URL, warn_if_unknown=False)
    return entladen


async def async_remove_entry(hass: HomeAssistant, entry: GartenplanEntry) -> None:
    """Gespeicherte Termine mit löschen."""
    frontend.async_remove_panel(hass, PANEL_URL, warn_if_unknown=False)
    await Store(hass, STORAGE_VERSION, DOMAIN).async_remove()
