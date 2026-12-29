"""Test the volume conversion."""

import pytest

from custom_components.dynacord_vzx.volume import VolumeRange

DEFAULT = VolumeRange(-60, 0)


@pytest.mark.parametrize(
    ("level", "volume"),
    [(-100, 0), (-60, 0), (-30, 0.5), (0, 1), (10, 1)],
)
def test_to_volume(level: float, volume: float) -> None:
    """Test that levels outside the range are limited."""
    assert DEFAULT.to_volume(level) == volume


@pytest.mark.parametrize(
    ("volume", "level"),
    [(0, -100), (0.01, -59.4), (0.5, -30), (1, 0)],
)
def test_to_level(volume: float, level: float) -> None:
    """Test that zero volume is silent and the rest follows the range."""
    assert DEFAULT.to_level(volume) == level


@pytest.mark.parametrize("volume_range", [DEFAULT, VolumeRange(-20, 10)])
def test_step(volume_range: VolumeRange) -> None:
    """Test that a step is always 2 dB."""
    volume = volume_range.to_volume(-10)
    assert volume_range.to_level(volume + volume_range.step) == -8
