"""Constants for the immich_images integration."""

DOMAIN = "immich_images"
CONF_WATCHED_ALBUMS = "watched_albums"
CONF_RECENT_DAYS = "recent_days"
DEFAULT_RECENT_DAYS = 30

# Minutes between two new images
CONF_REFRESH_INTERVAL = "refresh_interval"
DEFAULT_REFRESH_INTERVAL = 5
MIN_REFRESH_INTERVAL = 1
MAX_REFRESH_INTERVAL = 1440

SERVICE_NEXT_IMAGE = "next_image"
