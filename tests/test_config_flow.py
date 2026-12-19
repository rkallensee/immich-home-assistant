"""Tests for the config and options flows."""
from __future__ import annotations

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_API_KEY, CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest

from custom_components.immich_images.config_flow import normalize_host
from custom_components.immich_images.const import (
    CONF_RECENT_DAYS,
    CONF_REFRESH_INTERVAL,
    CONF_WATCHED_ALBUMS,
    DOMAIN,
)

from .conftest import ALBUM_ID, API, HOST, JSON


async def test_user_flow_creates_entry(hass: HomeAssistant, mock_immich, aioclient_mock):
    """Entering a reachable host and a valid API key creates an entry."""
    mock_immich()
    aioclient_mock.get(f"{API}/users/me", json={"name": "Test"}, headers=JSON)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "http://immich.test:2283", CONF_API_KEY: "test-api-key"}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Test @ immich.test"
    assert result["data"][CONF_API_KEY] == "test-api-key"


async def test_user_flow_rejected_api_key(hass: HomeAssistant, aioclient_mock):
    """A rejected API key shows an error on the form."""
    aioclient_mock.post(
        f"{API}/auth/validateToken", status=401, json={"message": "Invalid"}, headers=JSON
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_API_KEY: "wrong"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_options_flow(hass: HomeAssistant, config_entry, mock_immich):
    """The options page lists the albums and saves the recent period and interval."""
    mock_immich()
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_WATCHED_ALBUMS: [ALBUM_ID], CONF_RECENT_DAYS: 14, CONF_REFRESH_INTERVAL: 10},
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.options == {
        CONF_WATCHED_ALBUMS: [ALBUM_ID],
        CONF_RECENT_DAYS: 14,
        CONF_REFRESH_INTERVAL: 10,
    }
    state = hass.states.get("image.immich_images_random_recent_image")
    assert state.attributes["recent_days"] == 14


async def test_reauth_flow_updates_api_key(hass: HomeAssistant, config_entry, mock_immich):
    """A new, accepted API key is saved and the entry is reloaded with it."""
    mock_immich()
    config_entry.add_to_hass(hass)

    result = await config_entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: "new-api-key"}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert config_entry.data == {CONF_HOST: HOST, CONF_API_KEY: "new-api-key"}
    assert config_entry.state is ConfigEntryState.LOADED


async def test_reauth_flow_rejected_api_key(hass: HomeAssistant, config_entry, aioclient_mock):
    """A new API key Immich rejects shows an error and keeps the old key."""
    aioclient_mock.post(
        f"{API}/auth/validateToken", status=401, json={"message": "Invalid"}, headers=JSON
    )
    config_entry.add_to_hass(hass)

    result = await config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: "still-wrong"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}
    assert config_entry.data[CONF_API_KEY] == "test-api-key"


@pytest.mark.parametrize(
    ("entered", "expected"),
    [
        ("immich.local:2283", "https://immich.local:2283/"),
        ("http://Immich.Local:2283", "http://immich.local:2283/"),
        ("https://example.test/immich", "https://example.test/immich"),
        (" http://192.168.1.5:2283/ ", "http://192.168.1.5:2283/"),
        ("http://example.test:2283/photos/", "http://example.test:2283/photos/"),
    ],
)
def test_normalize_host(entered, expected):
    """URLs are normalized the same way as with the former url-normalize package."""
    assert normalize_host(entered) == expected
