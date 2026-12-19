# Immich Images × Home Assistant ![GitHub Release](https://img.shields.io/github/v/release/rkallensee/immich-home-assistant) ![Validation status](https://img.shields.io/github/actions/workflow/status/rkallensee/immich-home-assistant/validate.yml?label=validation) ![Tests status](https://img.shields.io/github/actions/workflow/status/rkallensee/immich-home-assistant/tests.yml?label=tests)

This custom integration for Home Assistant allows you to display random pictures from your Immich instance right inside your dashboards.

> **Note:** This integration has been renamed from `immich` to `immich_images` to avoid conflicts with the core Home Assistant Immich integration.

### What is Immich?

Immich is a "high performance self-hosted photo and video backup solution".  
[Find more on their website](https://immich.app).

### What is Home Assistant?

Home Assistant provides "open source home automation that puts local control and privacy first".  
[Find more on their website](https://www.home-assistant.io).

## Installation

Install this component _via_ [HACS](https://hacs.xyz).

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?repository=immich-home-assistant&category=Integration&owner=rkallensee)

Restart Home Assistant once the integration has been installed.

## What can I do with this project?

As a suggestion, you could use this integration to create a picture frame. You can create a "pane" dashboard, and display your picture entity inside of it:

```yaml
type: panel
title: Photo frame
path: photo-frame
icon: mdi:image-frame
subview: true
cards:
  - type: picture-entity
    entity: image.immich_images_random_favorite_image
    show_state: false
    show_name: false
    aspect_ratio: "16:9"
    fit_mode: contain
```

You can then use this dashboard on a dedicated device in kiosk mode.

You could even display in onto a Nest Hub device with the [Home Assistant Cast](https://www.home-assistant.io/integrations/cast/#home-assistant-cast) feature − you can finally say goodbye to Google Photos! 🎉

```yaml
- service: cast.show_lovelace_view
  data:
    entity_id: media_player.<your-chromecast-device>
    dashboard_path: lovelace
    view_path: photo-frame
```

![A Nest Hub 2 showing a cat picture, straight from Home Assistant](assets/demo.jpg)

## How does it work?

The integration provides several `image` entities. Each entity will switch to a new random image every 5 minutes (configurable, see below).

| Entity | Shows |
| --- | --- |
| Random favorite image | A random image from your favorites |
| Random recent image | A random image taken in the last 30 days (configurable, see below) |
| Random image | A random image from your whole library |
| One entity per exposed album | A random image from that album |

All images are picked at random by your Immich server (the same way as in the Immich app's widget), so the integration needs Immich 3.2 or later. Archived and hidden images are not shown.

These entities can be displayed using standard lovelace cards − for example, the `picture`, or `picture-entity` cards.

<img src="assets/entity-card.png" width="600" alt="Example usage: a picture card showing a picture from Immich">

## Configuration

You can set up the Immich Images integration right from the web UI.

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=immich_images)

You will need to enter your instance's URL and an API key. You can generate it from your Account Settings, on your Immich instance.

<img src="assets/immich-api-key.png" width="600" alt="'API Keys' section on the Immich account settings page">

If Immich stops accepting the API key (for example because it was deleted), Home Assistant asks you for a new one under Settings → Devices & services, without removing the integration.

### Exposing other albums

By default, no albums are exposed as entities.

You can expose more albums on the integration's options page.

> [!WARNING]  
> Exposing many albums might consume a lot of resources on your Home Assistant machine, and will also increase the number of calls to your Immich instance.

<img src="assets/entity-list.png" width="600" alt="A list of four image entities provided by the Immich Images integration">

### Changing the period of the random recent image

The random recent image picks from images taken in the last 30 days by default. You can change the number of days on the integration's options page.

### Changing how often the image changes

By default, each entity switches to a new image every 5 minutes. You can set the number of minutes (1 to 1440) on the integration's options page.

### Showing the next image right away

The `immich_images.next_image` action switches the targeted entities to a new random image without waiting for the interval. For example, to show the next image when the picture is tapped:

```yaml
type: picture-entity
entity: image.immich_images_random_image
tap_action:
  action: perform-action
  perform_action: immich_images.next_image
  target:
    entity_id: image.immich_images_random_image
```

## Development

The tests run against Home Assistant's test harness with a mocked Immich server:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/python -m pytest
```

## Credits

This integration started as a fork of [outadoc/immich-home-assistant](https://github.com/outadoc/immich-home-assistant) by [@outadoc](https://github.com/outadoc), which hasn't been updated since 2024. Thanks for the original work!
