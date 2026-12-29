"""Config flow pour l'intégration MEL Collecte."""

from __future__ import annotations

import asyncio
import logging

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import MelCollecteAPI
from .const import (
    CONF_LANGUAGE,
    DEFAULT_INSTANCE_ID,
    DEFAULT_LANGUAGE,
    DEFAULT_LOOKAHEAD_DAYS,
    DEFAULT_UPDATE_INTERVAL,
    DEFAULT_VISIBLE_TYPES,
    DOMAIN,
    LANGUAGE_CHOICES,
    MAX_LOOKAHEAD_DAYS,
    MAX_UPDATE_INTERVAL,
    MIN_LOOKAHEAD_DAYS,
    MIN_UPDATE_INTERVAL,
    get_entry_language,
)

LOGGER = logging.getLogger(__name__)

# Délai accordé à une lecture de la MEL pendant la saisie de l'adresse
FLOW_TIMEOUT = 20


def _user_schema(defaults: dict | None = None) -> vol.Schema:
    """Formulaire d'ajout ; `defaults` rappelle la saisie après une erreur."""
    defaults = defaults or {}
    address = (
        vol.Required(CONF_ADDRESS, default=defaults[CONF_ADDRESS])
        if defaults.get(CONF_ADDRESS)
        else vol.Required(CONF_ADDRESS)
    )
    return vol.Schema(
        {
            address: str,
            vol.Optional(
                CONF_LANGUAGE, default=defaults.get(CONF_LANGUAGE, DEFAULT_LANGUAGE)
            ): vol.In(LANGUAGE_CHOICES),
        }
    )


class MelCollecteConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):  # type: ignore[call-arg]
    """Gestion du formulaire de configuration."""

    VERSION = 1

    async def async_step_user(self, user_input: dict | None = None):
        if user_input is None:
            return self.async_show_form(step_id="user", data_schema=_user_schema())

        address = user_input[CONF_ADDRESS].strip()
        await self.async_set_unique_id(address)
        self._abort_if_unique_id_configured()

        error = await self._async_check_address(address)
        if error:
            # le formulaire revient avec la saisie : rien n'est à retaper
            return self.async_show_form(
                step_id="user",
                data_schema=_user_schema(user_input),
                errors={"base": error},
            )

        return self.async_create_entry(
            title=address,
            data={
                "address": address,
                "instance_id": DEFAULT_INSTANCE_ID,
                CONF_LANGUAGE: user_input.get(CONF_LANGUAGE, DEFAULT_LANGUAGE),
            },
        )

    async def _async_check_address(self, address: str) -> str | None:
        """Vérifie que la MEL collecte à cette adresse ; renvoie le code d'erreur."""
        api = MelCollecteAPI(async_get_clientsession(self.hass))
        try:
            feature = await asyncio.wait_for(
                api.geocode_address(address), timeout=FLOW_TIMEOUT
            )
            if feature is None:
                return "address_not_found"

            address_id = (feature.get("properties") or {}).get("id")
            if not address_id:
                return "outside_coverage"

            coordinates = (feature.get("geometry") or {}).get("coordinates") or []
            has_position = isinstance(coordinates, list) and len(coordinates) >= 2
            collections = await asyncio.wait_for(
                api.fetch_waste_collections(
                    instance_id=DEFAULT_INSTANCE_ID,
                    address_id=address_id,
                    lat=coordinates[1] if has_position else None,
                    lon=coordinates[0] if has_position else None,
                ),
                timeout=FLOW_TIMEOUT,
            )
        except Exception as err:  # pylint: disable=broad-except
            # réseau coupé, délai dépassé, erreur ou réponse inattendue de la MEL
            LOGGER.warning("Vérification de l'adresse impossible : %s", err)
            return "cannot_connect"

        return None if collections else "outside_coverage"

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry):
        return MelCollecteOptionsFlow(config_entry)


class MelCollecteOptionsFlow(config_entries.OptionsFlowWithConfigEntry):
    """Permet d'ajuster les paramètres de l'intégration."""

    async def async_step_init(self, user_input: dict | None = None):
        if user_input is not None:
            visible_types = user_input.get("visible_types", "")
            parsed_types = (
                [t.strip() for t in visible_types.split(",") if t.strip()]
                if visible_types
                else []
            )
            return self.async_create_entry(
                data={**user_input, "visible_types": parsed_types}
            )

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        "update_interval",
                        default=self.config_entry.options.get(
                            "update_interval", DEFAULT_UPDATE_INTERVAL
                        ),
                    ): vol.All(
                        vol.Coerce(int),
                        vol.Range(min=MIN_UPDATE_INTERVAL, max=MAX_UPDATE_INTERVAL),
                    ),
                    vol.Optional(
                        "lookahead_days",
                        default=self.config_entry.options.get(
                            "lookahead_days", DEFAULT_LOOKAHEAD_DAYS
                        ),
                    ): vol.All(
                        vol.Coerce(int),
                        vol.Range(min=MIN_LOOKAHEAD_DAYS, max=MAX_LOOKAHEAD_DAYS),
                    ),
                    vol.Optional(
                        "visible_types",
                        default=",".join(
                            self.config_entry.options.get(
                                "visible_types", DEFAULT_VISIBLE_TYPES
                            )
                        ),
                    ): str,
                    vol.Optional(
                        CONF_LANGUAGE,
                        default=get_entry_language(self.config_entry),
                    ): vol.In(LANGUAGE_CHOICES),
                }
            ),
        )
