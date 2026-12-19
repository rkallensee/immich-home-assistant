"""Config flow for Immich Images integration."""
from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any
from urllib.parse import urlparse, urlsplit, urlunsplit

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_API_KEY, CONF_HOST
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import config_validation as cv

from .const import (
    CONF_RECENT_DAYS,
    CONF_REFRESH_INTERVAL,
    CONF_WATCHED_ALBUMS,
    DEFAULT_RECENT_DAYS,
    DEFAULT_REFRESH_INTERVAL,
    DOMAIN,
    MAX_REFRESH_INTERVAL,
    MIN_REFRESH_INTERVAL,
)
from .hub import ApiError, CannotConnect, ImmichHub, InvalidAuth

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_API_KEY): str,
    }
)

STEP_REAUTH_DATA_SCHEMA = vol.Schema({vol.Required(CONF_API_KEY): str})


def normalize_host(host: str) -> str:
    """Normalize the Immich URL the user entered.

    Adds https:// when no scheme is given, lowercases the scheme and host name
    and adds a trailing slash when there is no path, e.g.
    "Immich.local:2283" becomes "https://immich.local:2283/".
    """
    host = host.strip()
    if "://" not in host:
        host = f"https://{host}"

    parts = urlsplit(host)
    return urlunsplit(
        (parts.scheme.lower(), parts.netloc.lower(), parts.path or "/", parts.query, "")
    )


async def validate_input(hass: HomeAssistant, data: dict[str, Any]) -> dict[str, Any]:
    """Validate the user input allows us to connect.

    Data has the keys from STEP_USER_DATA_SCHEMA with values provided by the user.
    """

    url = normalize_host(data[CONF_HOST])
    api_key = data[CONF_API_KEY]

    hub = ImmichHub(hass, host=url, api_key=api_key)

    if not await hub.authenticate():
        raise InvalidAuth

    user_info = await hub.get_my_user_info()
    username = user_info["name"]
    clean_hostname = urlparse(url).hostname

    # Return info that you want to store in the config entry.
    return {
        "title": f"{username} @ {clean_hostname}",
        "data": {CONF_HOST: url, CONF_API_KEY: api_key},
    }


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for immich_images."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                info = await validate_input(self.hass, user_input)
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            else:
                return self.async_create_entry(title=info["title"], data=user_input)

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_DATA_SCHEMA, errors=errors
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> FlowResult:
        """Start asking for a new API key after Immich rejected the current one."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Ask for a new API key, check it and update the entry with it."""
        reauth_entry = self._get_reauth_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            hub = ImmichHub(
                self.hass,
                host=reauth_entry.data[CONF_HOST],
                api_key=user_input[CONF_API_KEY],
            )
            try:
                if not await hub.authenticate():
                    raise InvalidAuth
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            else:
                return self.async_update_reload_and_abort(
                    reauth_entry, data_updates={CONF_API_KEY: user_input[CONF_API_KEY]}
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=STEP_REAUTH_DATA_SCHEMA,
            errors=errors,
            description_placeholders={
                "name": reauth_entry.title,
                "host": reauth_entry.data[CONF_HOST],
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        """Create the options flow."""
        return OptionsFlowHandler()


class OptionsFlowHandler(config_entries.OptionsFlow):
    """Immich Images options flow handler."""

    # Home Assistant provides self.config_entry; since 2025.12 it can no longer be set

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        # Get a connection to the hub in order to list the available albums
        url = self.config_entry.data[CONF_HOST]
        api_key = self.config_entry.data[CONF_API_KEY]
        hub = ImmichHub(self.hass, host=url, api_key=api_key)

        try:
            if not await hub.authenticate():
                raise InvalidAuth
            # Get the list of albums and create a mapping of album id to album name
            albums = await hub.list_all_albums()
        except (ApiError, CannotConnect, InvalidAuth):
            return self.async_abort(reason="cannot_connect")
        album_map = {album["id"]: album["albumName"] for album in albums}

        # Filter out any album ids that are no longer returned by the API
        current_albums_value = [
            album
            for album in self.config_entry.options.get(CONF_WATCHED_ALBUMS, [])
            if album in album_map
        ]

        # Allow the user to select which albums they want to create entities for
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_WATCHED_ALBUMS,
                        default=current_albums_value,
                    ): cv.multi_select(album_map),
                    vol.Required(
                        CONF_RECENT_DAYS,
                        default=self.config_entry.options.get(
                            CONF_RECENT_DAYS, DEFAULT_RECENT_DAYS
                        ),
                    ): vol.All(vol.Coerce(int), vol.Range(min=1, max=3650)),
                    vol.Required(
                        CONF_REFRESH_INTERVAL,
                        default=self.config_entry.options.get(
                            CONF_REFRESH_INTERVAL, DEFAULT_REFRESH_INTERVAL
                        ),
                    ): vol.All(
                        vol.Coerce(int),
                        vol.Range(min=MIN_REFRESH_INTERVAL, max=MAX_REFRESH_INTERVAL),
                    ),
                }
            ),
        )
