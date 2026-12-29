# Dynacord VZX for Home Assistant

Lets Home Assistant users control the zones of a Dynacord VZX-8 zone audio processor.

## Language

**Mixer**:
One physical VZX-8 unit, identified by its serial number.
_Avoid_: Amplifier, hub, controller

**Zone**:
One of the eight fixed audio outputs of a Mixer, identified by its number (1-8). Its name is a changeable label, not its identity.
_Avoid_: Room, area, channel, player

**Zone level**:
The output level of a Zone in dB, from -100 to +10.
_Avoid_: Gain, volume (when speaking of dB)

**Volume**:
The 0-100% position a Home Assistant user sees for a Zone, derived from the Zone level through the Volume range.
_Avoid_: Level (when speaking of percent)

**Volume range**:
The span of Zone levels that Volume covers on one Mixer, chosen by the user.
_Avoid_: Limits, constraints

**Mute**:
A Zone's silenced state, independent of its Zone level. A muted Zone is still on.
_Avoid_: Off

**Open Interface**:
The Mixer's documented third-party control interface, which must be enabled on the Mixer before use.
_Avoid_: API, OCA
