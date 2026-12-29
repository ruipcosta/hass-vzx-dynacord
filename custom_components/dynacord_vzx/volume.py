"""Conversion between zone level in dB and volume from 0 to 1."""

from dataclasses import dataclass

from .const import VOLUME_STEP_DB
from .open_interface import MIN_LEVEL


@dataclass(frozen=True, slots=True)
class VolumeRange:
    """The span of zone levels, in dB, that the volume covers."""

    minimum: float
    maximum: float

    @property
    def step(self) -> float:
        """Return the volume change of one volume up or down."""
        return VOLUME_STEP_DB / (self.maximum - self.minimum)

    def to_volume(self, level: float) -> float:
        """Return the volume for a level, limited to 0 to 1."""
        volume = (level - self.minimum) / (self.maximum - self.minimum)
        return min(1.0, max(0.0, volume))

    def to_level(self, volume: float) -> float:
        """Return the level for a volume. Zero volume is as silent as possible."""
        if volume <= 0:
            return MIN_LEVEL
        return round(self.minimum + volume * (self.maximum - self.minimum), 1)
