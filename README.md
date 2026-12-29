# Dynacord VZX for Home Assistant

Control the zones of a [Dynacord VZX-8](https://www.dynacord.com/product/vzx-8) zone audio processor from Home Assistant.

This is an unofficial community project. It is not made, endorsed or supported by Dynacord.

## What you can do

The integration adds your mixer as a device with eight media players, one for each zone. Each media player can:

- set the volume, or turn it up and down in steps of 2 dB
- mute and unmute the zone

For example, you can lower the music at closing time, mute a room while a meeting is running, or put the volume of every zone on one dashboard.

## Supported devices

- Dynacord VZX-8, tested with firmware 2.1.1893

Other Dynacord products are not supported.

## Before you start

1. Enable the **Open Interface** in the web interface of the mixer. It has no password or encryption, so keep the mixer on a network you trust.
2. Make sure Home Assistant can reach the mixer on TCP port 8989.
3. Use Home Assistant 2026.11 or later.

## Installation

1. In Home Assistant, go to **Settings** > **Marketplace**.
2. Add `https://github.com/ruipcosta/hass-vzx-dynacord` as a custom repository of the type integration, and install **Dynacord VZX**.
3. Go to **Settings** > **Devices & services**. If the mixer was discovered, select **Add**. Otherwise, select **Add integration** and search for **Dynacord VZX**.

| Field | Description |
| --- | --- |
| Host | The IP address or hostname of the mixer. The hostname is on the label on its back, for example `VZX-abcdef.local`. If the hostname does not work, use the IP address. |

## Volume range

Zone levels go from -100 to +10 dB, but most of that range is hardly audible. You can choose which part the volume covers, for all zones of a mixer: go to **Settings** > **Devices & services** > **Dynacord VZX** and open the options.

| Option | Default | Description |
| --- | --- | --- |
| Lowest level | -60 dB | The zone level just above 0% volume. |
| Level at 100% | 0 dB | The zone level at 100% volume. Values above 0 dB boost the signal. |

The range must span at least 10 dB. At 0% volume, the zone is always set to -100 dB.

## Good to know

- Media players are always **on**, because the mixer does not report whether a zone is playing. They are **unavailable** while the mixer cannot be reached or is not ready.
- Changing the volume of a muted zone does not unmute it.
- If a zone level is outside the volume range, the volume shows 0% or 100%. The level itself is not changed.
- Zone names follow the mixer, unless you rename the entity in Home Assistant.
- Disable the entities of zones you do not use.

## How data is updated

The mixer sends changes made in its web interface to Home Assistant immediately. Home Assistant also rereads all values every 30 seconds, because changes made by other systems through the Open Interface may not be sent.

## Example automation

Lower the volume of a zone every evening:

```yaml
automation:
  - alias: "Quiet bar in the evening"
    triggers:
      - trigger: time
        at: "22:00:00"
    actions:
      - action: media_player.volume_set
        target:
          entity_id: media_player.vzx_abcdef_zone_1
        data:
          volume_level: 0.4
```

## Known limitations

- The Open Interface has no control over sources, so you cannot select what a zone plays.
- Actions, status flags and restarting the mixer are not supported yet.

## Troubleshooting

**Cannot connect:** check that the Open Interface is enabled, and try the IP address instead of the hostname.

**The mixer is not discovered:** discovery uses mDNS, which usually does not cross VLANs or subnets. Add the mixer by its IP address.

**The mixer got a new address:** a discovered mixer is updated automatically. Otherwise, select **Reconfigure** in the menu of the integration entry.

To [report a problem](https://github.com/ruipcosta/hass-vzx-dynacord/issues), include the diagnostics, which you can download from the menu of the integration entry. They do not contain the address, serial number or names of your mixer.

## Removal

1. Go to **Settings** > **Devices & services** > **Dynacord VZX**, and delete the entry from its menu.
2. Remove **Dynacord VZX** in the Marketplace, and restart Home Assistant.

Your mixer is not changed.
