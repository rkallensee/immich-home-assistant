"""Tests for setting up and unloading the integration."""
from __future__ import annotations

import aiohttp

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant

from .conftest import API, JSON

ENTITY_IDS = [
    "image.immich_images_random_favorite_image",
    "image.immich_images_random_recent_image",
    "image.immich_images_random_image",
    "image.immich_images_holidays",
]


async def test_setup_creates_entities(hass: HomeAssistant, config_entry, mock_immich):
    """A working Immich gives the three random entities and one per watched album."""
    mock_immich()
    config_entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.LOADED
    assert sorted(hass.states.async_entity_ids("image")) == sorted(ENTITY_IDS)
    state = hass.states.get("image.immich_images_random_image")
    assert state.attributes["friendly_name"] == "Immich Images Random image"

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.NOT_LOADED


async def test_setup_retries_when_immich_is_unreachable(
    hass: HomeAssistant, config_entry, aioclient_mock
):
    """Home Assistant retries the setup later when Immich cannot be reached."""
    aioclient_mock.post(f"{API}/auth/validateToken", exc=aiohttp.ClientError())
    config_entry.add_to_hass(hass)

    await hass.config_entries.async_setup(config_entry.entry_id)

    assert config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_retries_on_server_error(
    hass: HomeAssistant, config_entry, aioclient_mock
):
    """A server error (e.g. a reverse proxy still starting) is retried too."""
    aioclient_mock.post(f"{API}/auth/validateToken", status=502, text="Bad Gateway")
    config_entry.add_to_hass(hass)

    await hass.config_entries.async_setup(config_entry.entry_id)

    assert config_entry.state is ConfigEntryState.SETUP_RETRY


def _reauth_flows(hass: HomeAssistant, config_entry) -> list:
    return [
        flow
        for flow in hass.config_entries.flow.async_progress()
        if flow["context"]["source"] == SOURCE_REAUTH
        and flow["context"]["entry_id"] == config_entry.entry_id
    ]


async def test_setup_starts_reauth_on_rejected_api_key(
    hass: HomeAssistant, config_entry, aioclient_mock
):
    """A rejected API key is not retried, but asks the user for a new one."""
    aioclient_mock.post(
        f"{API}/auth/validateToken", status=401, json={"message": "Invalid API key"}, headers=JSON
    )
    config_entry.add_to_hass(hass)

    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    assert len(_reauth_flows(hass, config_entry)) == 1
