"""Tests pour les événements et services dans __init__.py."""

from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timedelta, timezone

import pytest

from custom_components.mel_collecte import async_setup_entry, async_unload_entry
from custom_components.mel_collecte.const import DOMAIN, EVENT_COLLECTION_UPCOMING


@pytest.mark.asyncio
async def test_async_setup_entry_registers_services_and_fires_events():
    """Test setup entry registers services and correctly fires the upcoming event."""
    hass = MagicMock()
    hass.data = {}

    # Mock services
    hass.services.async_register = MagicMock()
    hass.services.async_remove = MagicMock()

    # Mock config entries
    hass.config_entries.async_forward_entry_setups = AsyncMock(return_value=True)
    hass.config_entries.async_unload_platforms = AsyncMock(return_value=True)

    # Mock bus
    hass.bus.async_fire = MagicMock()

    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.data = {"address": "Test Address", "instance_id": "123"}
    entry.options = {}

    now = datetime(2025, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
    # Event starting in 12 hours (offset is default 24, so it should fire)
    event_start = now + timedelta(hours=12)

    with patch(
        "custom_components.mel_collecte.api.MelCollecteAPI"
    ) as mock_api_cls, patch(
        "custom_components.mel_collecte.__init__.MelCollecteCoordinator.async_config_entry_first_refresh",
        new_callable=AsyncMock,
        create=True,
    ) as _mock_refresh, patch(
        "custom_components.mel_collecte.__init__.MelCollecteCoordinator.async_add_listener",
        create=True,
    ) as mock_add_listener, patch(
        "homeassistant.util.dt.utcnow", return_value=now
    ):

        mock_api_cls.return_value = MagicMock()

        hass.async_create_task = AsyncMock()

        hass.tracked_intervals = []
        result = await async_setup_entry(hass, entry)
        assert result is True

        # une horloge vérifie les collectes à venir chaque minute
        ((clock, interval),) = hass.tracked_intervals
        assert interval == timedelta(minutes=1)
        assert clock is mock_add_listener.call_args[0][0]

        assert hass.services.async_register.call_count == 2

        coordinator = hass.data[DOMAIN]["test_entry"]["coordinator"]

        coordinator.data = {
            "events": [
                {
                    "collection_id": "col_1",
                    "garbage_types": ["omr"],
                    "garbage_types_friendly": ["OMR"],
                    "start": event_start,
                    "end": event_start + timedelta(hours=1),
                    "name": "Collecte OMR",
                }
            ]
        }

        # Trigger the listener manually using the captured callback
        listener = mock_add_listener.call_args[0][0]

        import inspect

        if inspect.iscoroutinefunction(listener):
            await listener()
        else:
            listener()

        if hass.async_create_task.called:
            scheduled_coro = hass.async_create_task.call_args[0][0]
            await scheduled_coro

        assert hass.bus.async_fire.call_count == 1
        args, kwargs = hass.bus.async_fire.call_args
        assert args[0] == f"{DOMAIN}.{EVENT_COLLECTION_UPCOMING}"
        assert args[1]["collection_id"] == "col_1"
        assert args[1]["hours_until"] == 12

        # Call it again to test that it doesn't fire twice
        hass.async_create_task.reset_mock()
        if inspect.iscoroutinefunction(listener):
            await listener()
        else:
            listener()

        if hass.async_create_task.called:
            scheduled_coro = hass.async_create_task.call_args[0][0]
            await scheduled_coro

        assert hass.bus.async_fire.call_count == 1

        # L'horloge émet le rappel sans attendre la relecture hebdomadaire
        coordinator.data["events"].append(
            {
                "collection_id": "col_2",
                "garbage_types": ["emb"],
                "garbage_types_friendly": ["Emballages"],
                "start": now + timedelta(hours=30),
                "end": now + timedelta(hours=31),
                "name": "Collecte emballages",
            }
        )
        listener()
        assert hass.bus.async_fire.call_count == 1  # encore trop tôt

        later = now + timedelta(hours=7)
        with patch("homeassistant.util.dt.utcnow", return_value=later):
            listener(later)
            listener(later)
        assert hass.bus.async_fire.call_count == 2
        assert hass.bus.async_fire.call_args[0][1]["collection_id"] == "col_2"
        assert hass.bus.async_fire.call_args[0][1]["hours_until"] == 23

        # une collecte passée est oubliée
        after = now + timedelta(hours=13)
        with patch("homeassistant.util.dt.utcnow", return_value=after):
            listener(after)
        assert coordinator.fired_events == {
            ("col_2", (now + timedelta(hours=30)).isoformat())
        }

        unload_result = await async_unload_entry(hass, entry)
        assert unload_result is True
        assert hass.services.async_remove.call_count == 2


def _hass():
    hass = MagicMock()
    hass.data = {}
    hass.config_entries.async_forward_entry_setups = AsyncMock(return_value=True)
    hass.config_entries.async_unload_platforms = AsyncMock(return_value=True)
    hass.tracked_intervals = []
    return hass


def _entry(entry_id="adresse_1"):
    entry = MagicMock()
    entry.entry_id = entry_id
    entry.data = {"address": "Test", "instance_id": "123"}
    entry.options = {}
    return entry


async def _setup(hass, entry):
    with patch("custom_components.mel_collecte.api.MelCollecteAPI"), patch(
        "custom_components.mel_collecte.__init__.MelCollecteCoordinator.async_config_entry_first_refresh",
        new_callable=AsyncMock,
        create=True,
    ), patch(
        "custom_components.mel_collecte.__init__.MelCollecteCoordinator.async_add_listener",
        create=True,
    ) as add_listener:
        assert await async_setup_entry(hass, entry) is True
    handlers = {
        call.args[1]: call.args[2]
        for call in hass.services.async_register.call_args_list
    }
    schemas = {
        call.args[1]: call.kwargs["schema"]
        for call in hass.services.async_register.call_args_list
    }
    return (
        hass.data[DOMAIN][entry.entry_id]["coordinator"],
        add_listener,
        handlers,
        schemas,
    )


@pytest.fixture(autouse=True)
def _empty_storage():
    from homeassistant.helpers.storage import Store

    Store.saved.clear()
    yield
    Store.saved.clear()


@pytest.mark.asyncio
async def test_reminder_is_not_sent_again_after_a_restart():
    """Un redémarrage avant la collecte ne renvoie pas le rappel déjà émis."""
    now = datetime(2025, 1, 1, 10, 0, tzinfo=timezone.utc)
    events = [
        {
            "collection_id": 42,
            "garbage_types": ["omr"],
            "garbage_types_friendly": ["OMR"],
            "start": now + timedelta(hours=12),
            "end": now + timedelta(hours=13),
            "name": "OMR",
        }
    ]
    with patch("homeassistant.util.dt.utcnow", return_value=now):
        hass, entry = _hass(), _entry()
        coordinator, add_listener, _, _ = await _setup(hass, entry)
        coordinator.data = {"events": events}
        add_listener.call_args[0][0]()
        assert hass.bus.async_fire.call_count == 1

        # redémarrage : nouvelle instance, même mémoire sur disque
        hass2 = _hass()
        coordinator2, add_listener2, _, _ = await _setup(hass2, _entry())
        assert coordinator2.fired_events == {(42, events[0]["start"].isoformat())}
        coordinator2.data = {"events": events}
        add_listener2.call_args[0][0]()
        assert hass2.bus.async_fire.call_count == 0


@pytest.mark.asyncio
async def test_offset_is_validated_and_kept_after_a_restart():
    import voluptuous as vol

    hass, entry = _hass(), _entry()
    coordinator, _, handlers, schemas = await _setup(hass, entry)
    schema = schemas["set_collection_offset"]

    for bad in (0, -5, 169, "abc"):
        with pytest.raises(vol.Invalid):
            schema({"hours_before": bad})
    assert schema({})["hours_before"] == 24

    call = MagicMock()
    call.data = schema({"hours_before": "12"})
    await handlers["set_collection_offset"](call)
    assert coordinator.collection_offset_hours == 12

    coordinator2, _, _, _ = await _setup(_hass(), _entry())
    assert coordinator2.collection_offset_hours == 12


@pytest.mark.asyncio
async def test_unknown_entry_id_is_refused():
    from homeassistant.exceptions import ServiceValidationError

    hass, entry = _hass(), _entry()
    coordinator, _, handlers, _ = await _setup(hass, entry)
    coordinator.async_request_refresh = AsyncMock()

    call = MagicMock()
    call.data = {"entry_id": "inconnu"}
    for name in ("force_refresh", "set_collection_offset"):
        with pytest.raises(ServiceValidationError):
            await handlers[name](call)

    call.data = {"entry_id": "adresse_1"}
    await handlers["force_refresh"](call)
    coordinator.async_request_refresh.assert_awaited_once()


@pytest.mark.asyncio
async def test_removing_the_entry_clears_its_storage():
    from custom_components.mel_collecte import async_remove_entry
    from homeassistant.helpers.storage import Store

    hass, entry = _hass(), _entry()
    _, _, handlers, schemas = await _setup(hass, entry)
    call = MagicMock()
    call.data = schemas["set_collection_offset"]({"hours_before": 6})
    await handlers["set_collection_offset"](call)
    assert Store.saved

    await async_remove_entry(hass, entry)
    assert not Store.saved
