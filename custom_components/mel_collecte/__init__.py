"""Initialisation de l'intégration MEL Collecte."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util
import voluptuous as vol

try:  # pragma: no cover - fallback pour exécution hors HA (tests)
    from homeassistant.helpers import aiohttp_client
except ImportError:  # pragma: no cover

    class _DummySession:  # type: ignore
        """Session factice pour les tests."""

    class aiohttp_client:  # type: ignore
        @staticmethod
        def async_get_clientsession(hass: HomeAssistant) -> _DummySession:
            return _DummySession()


from .api import MelCollecteAPI
from .const import (
    DATA_COORDINATOR,
    DEFAULT_COLLECTION_OFFSET,
    DEFAULT_LOOKAHEAD_DAYS,
    DEFAULT_UPDATE_INTERVAL,
    DEFAULT_VISIBLE_TYPES,
    DOMAIN,
    EVENT_COLLECTION_UPCOMING,
    MAX_COLLECTION_OFFSET,
    MIN_COLLECTION_OFFSET,
    get_entry_language,
)
from .coordinator import MelCollecteCoordinator

LOGGER = logging.getLogger(__name__)

EVENT_CHECK_INTERVAL = timedelta(minutes=1)

DATA_STORE = "store"
STORAGE_VERSION = 1
# Les rappels déjà émis sont écrits sur disque quelques secondes après coup
SAVE_DELAY = 5


def _storage_key(entry_id: str) -> str:
    return f"{DOMAIN}.{entry_id}"


def _state_to_save(coordinator: MelCollecteCoordinator) -> dict:
    """Ce qui doit survivre à un redémarrage : le délai et les rappels émis."""
    return {
        "offset": coordinator.collection_offset_hours,
        "fired": sorted([list(key) for key in coordinator.fired_events], key=str),
    }


def _target_coordinators(
    hass: HomeAssistant, entry_id: str | None
) -> list[tuple[MelCollecteCoordinator, Store]]:
    """Les adresses visées par un service : une seule, ou toutes."""
    stored = hass.data.get(DOMAIN, {})
    if entry_id is None:
        selected = list(stored.values())
    elif entry_id in stored:
        selected = [stored[entry_id]]
    else:
        raise ServiceValidationError(
            f"Aucune adresse MEL Collecte ne porte l'identifiant {entry_id}"
        )
    return [(item[DATA_COORDINATOR], item[DATA_STORE]) for item in selected]


PLATFORMS: list[str] = ["binary_sensor", "calendar", "sensor"]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Déclarer les cartes et installer les modèles d'automatisation."""
    try:
        from homeassistant.loader import async_get_integration

        from .dashboard import async_register_dashboard

        integration = await async_get_integration(hass, DOMAIN)
        await async_register_dashboard(hass, str(integration.version))
    except Exception as err:  # pylint: disable=broad-except
        # les cartes sont un plus : les capteurs doivent fonctionner sans elles
        LOGGER.warning("Cartes MEL Collecte non chargées : %s", err)
    try:
        from .blueprints import install_blueprints

        await hass.async_add_executor_job(install_blueprints, hass.config.path())
    except Exception as err:  # pylint: disable=broad-except
        # les modèles d'automatisation sont un plus, eux aussi
        LOGGER.warning("Modèles d'automatisation MEL Collecte non installés : %s", err)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Créer l'intégration à partir d'une entrée de configuration."""
    hass.data.setdefault(DOMAIN, {})

    session = aiohttp_client.async_get_clientsession(hass)
    api = MelCollecteAPI(session)

    options = entry.options or {}
    update_interval_days = options.get("update_interval", DEFAULT_UPDATE_INTERVAL)
    lookahead_days = options.get("lookahead_days", DEFAULT_LOOKAHEAD_DAYS)
    visible_types = options.get("visible_types", DEFAULT_VISIBLE_TYPES)

    coordinator = MelCollecteCoordinator(
        hass,
        api,
        address=entry.data["address"],
        instance_id=entry.data["instance_id"],
        lat=entry.data.get("lat"),
        lon=entry.data.get("lon"),
        update_interval_days=update_interval_days,
        lookahead_days=lookahead_days,
        visible_types=visible_types if visible_types else None,
        language=get_entry_language(entry),
    )
    await coordinator.async_config_entry_first_refresh()

    # Sans cette mémoire, un redémarrage dans les heures précédant une collecte
    # renverrait le rappel, et le délai choisi reviendrait à 24 heures.
    store: Store = Store(hass, STORAGE_VERSION, _storage_key(entry.entry_id))
    saved = await store.async_load() or {}
    offset = saved.get("offset")
    if isinstance(offset, int) and (
        MIN_COLLECTION_OFFSET <= offset <= MAX_COLLECTION_OFFSET
    ):
        coordinator.collection_offset_hours = offset
    coordinator.fired_events = {
        (key[0], key[1])
        for key in saved.get("fired") or []
        if isinstance(key, list) and len(key) == 2
    }

    hass.data[DOMAIN][entry.entry_id] = {
        DATA_COORDINATOR: coordinator,
        DATA_STORE: store,
    }

    @callback
    def _fire_upcoming_events(_now: datetime | None = None) -> None:
        """Émet l'événement de rappel des collectes entrées dans le délai."""
        if not coordinator.data:
            return

        now = dt_util.utcnow()
        before = set(coordinator.fired_events)
        upcoming: set[tuple[str, str]] = set()
        for event in coordinator.data.get("events", []):
            start = event["start"]
            time_until = start - now
            hours_until = time_until.total_seconds() / 3600

            if 0 <= hours_until <= coordinator.collection_offset_hours:
                event_key = (event["collection_id"], start.isoformat())
                upcoming.add(event_key)
                if event_key not in coordinator.fired_events:
                    coordinator.fired_events.add(event_key)

                    payload = {
                        "entry_id": entry.entry_id,
                        "address": entry.data.get("address"),
                        "collection_id": event["collection_id"],
                        "collection_name": event.get("name"),
                        "garbage_types": event["garbage_types"],
                        "garbage_types_friendly": event["garbage_types_friendly"],
                        "start": start.isoformat(),
                        "end": event["end"].isoformat(),
                        "days_until": time_until.days,
                        "hours_until": int(hours_until),
                    }
                    hass.bus.async_fire(
                        f"{DOMAIN}.{EVENT_COLLECTION_UPCOMING}", payload
                    )
        # les collectes passées n'ont plus à être retenues
        coordinator.fired_events &= upcoming
        if coordinator.fired_events != before:
            store.async_delay_save(lambda: _state_to_save(coordinator), SAVE_DELAY)

    entry.async_on_unload(coordinator.async_add_listener(_fire_upcoming_events))
    # Les données ne sont relues qu'une fois par semaine : sans cette horloge,
    # le rappel ne partirait qu'à ce moment-là, et non à l'approche de la collecte.
    entry.async_on_unload(
        async_track_time_interval(hass, _fire_upcoming_events, EVENT_CHECK_INTERVAL)
    )

    async def async_handle_refresh_service(call):
        """Relit tout de suite les données d'une adresse, ou de toutes."""
        for coord, _store in _target_coordinators(hass, call.data.get("entry_id")):
            await coord.async_request_refresh()

    hass.services.async_register(
        DOMAIN,
        "force_refresh",
        async_handle_refresh_service,
        schema=vol.Schema({vol.Optional("entry_id"): str}),
    )

    async def async_handle_set_offset_service(call):
        """Règle le délai du rappel, et le garde après un redémarrage."""
        hours_before = call.data.get("hours_before", DEFAULT_COLLECTION_OFFSET)
        for coord, coord_store in _target_coordinators(hass, call.data.get("entry_id")):
            coord.collection_offset_hours = hours_before
            await coord_store.async_save(_state_to_save(coord))

    hass.services.async_register(
        DOMAIN,
        "set_collection_offset",
        async_handle_set_offset_service,
        schema=vol.Schema(
            {
                vol.Optional("entry_id"): str,
                vol.Optional(
                    "hours_before", default=DEFAULT_COLLECTION_OFFSET
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_COLLECTION_OFFSET, max=MAX_COLLECTION_OFFSET),
                ),
            }
        ),
    )

    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Recharger l'intégration quand les options changent (ex. langue)."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Retirer l'intégration."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
        if not hass.data[DOMAIN]:
            hass.services.async_remove(DOMAIN, "force_refresh")
            hass.services.async_remove(DOMAIN, "set_collection_offset")
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Efface la mémoire des rappels quand l'adresse est supprimée."""
    await Store(hass, STORAGE_VERSION, _storage_key(entry.entry_id)).async_remove()
