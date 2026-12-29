"""Constants for the Dynacord VZX integration."""

from typing import Final

DOMAIN: Final = "dynacord_vzx"
MANUFACTURER: Final = "Dynacord"
MODEL: Final = "VZX-8"

CONF_FIRMWARE: Final = "firmware"
CONF_MIN_LEVEL: Final = "min_level"
CONF_MAX_LEVEL: Final = "max_level"

DEFAULT_MIN_LEVEL: Final = -60.0
DEFAULT_MAX_LEVEL: Final = 0.0
MIN_RANGE_DB: Final = 10.0
VOLUME_STEP_DB: Final = 2.0
