# Philips Hue scenes in Home Assistant without the Hue Bridge (ZHA)

Philips Hue lights in Home Assistant over Zigbee (ZHA), without the Hue Bridge: two dashboard pages replace the Hue app, with 146 Hue-style scene presets, your own scenes captured from the current lights, Fade and Shuffle dynamic scenes, a sleep timer and the Hue dimmer switch. It all runs locally.

> Configuration and a small custom component (`room_scenes`) to adapt to your own lights, not a one-click integration.

![Scenes page: light controls, room card, management tiles and the start of the preset gallery (French UI)](screenshots/scenes.png)

![Architecture: Hue lights and dimmer on ZHA, room_scenes, scene_presets and the two dashboard pages](architecture.svg)

<details>
<summary>More screenshots (French UI, on a custom black theme that isn't part of this repo)</summary>

| | |
| --- | --- |
| ![Fade settings, sleep timer and the move/rename panel](screenshots/scenes-page-1.jpg) | ![Add and capture panels](screenshots/manage-add-capture.jpg) |
| ![Room card opened: brightness slider, own scenes and one tile per light](screenshots/room-card.jpg) | ![Lights page: brightness and white temperature of the group, then of each lamp](screenshots/lights.png) |
| ![Preset gallery: Cozy, Party vibes and Serenity categories](screenshots/scenes-page-2.jpg) | ![Preset gallery: Dreamy, Peaceful, Sunrise and Luxurious categories](screenshots/scenes-page-3.jpg) |

</details>

## Features

| Hue app | Here | Provided by |
| --- | --- | --- |
| Lights on/off, brightness, colour | Lights page: one tile per light + the group; a lit light tints its tile with its real colour | native HA cards + `card-mod` (optional) |
| Scene gallery | 146 presets in 23 categories; hold = colours shuffled across lights | `scene_presets` |
| Own scenes, save current state | Hue-app-style room card + panels to add, capture, rename, move, remove, folded behind a menu | `hue-like-light-card` + `room_scenes` (this repo) |
| Dynamic scenes | Fade (colours rotate, interval 3–60 s, transition 0.5–10 s) and Shuffle, with the colours of any captured scene or gallery preset | scripts + `room_scenes` (this repo) |
| Dimmer switch | 4 buttons mapped to automations | automations (this repo) |
| Sleep timer | 1–120 min | script + automation (this repo) |
| Colour circles of the light dialog | follow your last 8 picked colours | script + automation (this repo) |

Not replaced: Hue Sync (screen sync).

## Requirements

- Home Assistant 2026.12 or newer, with ZHA and a Zigbee coordinator; Hue lights and dimmer reset and paired directly
- HACS: [hue-like-light-card](https://github.com/Gh61/lovelace-hue-like-light-card), [auto-entities](https://github.com/thomasloven/lovelace-auto-entities), [scene_presets](https://github.com/Hypfer/hass-scene_presets); optional: [card-mod](https://github.com/thomasloven/lovelace-card-mod) for the colour glow of the Lights page and the phone layout fixes of the Scenes page
- Pillow and PyYAML (bundled with Home Assistant)
- `scene: !include scenes.yaml` in `configuration.yaml` (the default) for capture
- Recorder on SQLite (the default) for the colour circles

## Installation

1. Add this repository to HACS as a custom repository (type Integration), or copy [`custom_components/room_scenes/`](custom_components/room_scenes/) to your config folder. The two JavaScript files of the Scenes page come with it, there is no dashboard resource to add.
2. Add to `configuration.yaml`:

   ```yaml
   homeassistant:
     packages: !include_dir_named packages

   room_scenes:
     lights:              # the lights `capture` saves, and Shuffle and Fade use
       - light.living_room_1
       - light.living_room_2
     group: light.living_room_all   # optional: never saved in a capture
   ```

3. Copy to `packages/`: [`scene-list-package.yaml`](examples/scene-list-package.yaml) (light group and dropdowns), [`management-package.yaml`](examples/management-package.yaml) (add, capture, rename, move, remove), [`effects-package.yaml`](examples/effects-package.yaml) (Shuffle, Fade, sleep timer), and [`dimmer-package.yaml`](examples/dimmer-package.yaml) if you have a dimmer. The component adds a file of its own there, `packages/room_scenes_tiles.yaml`, with the image of single-colour scenes: leave it in place.
4. Add the two pages to your dashboard: [`scenes-view.yaml`](examples/scenes-view.yaml) and [`lights-view.yaml`](examples/lights-view.yaml), each one is an entry of `views:`. The gallery is complete: one card for each of the 146 presets of scene_presets, tap to apply, hold to shuffle the colours.
5. Put your own lights in place of `light.living_room_1` to `light.living_room_7`: in `configuration.yaml`, in the group of `scene-list-package.yaml` and in the two views. Everything else goes through the group. If you copied `dimmer-package.yaml`, also replace the 7 `<dimmer IEEE>` in it with the address of your dimmer (Settings > Devices & services > Zigbee Home Automation > your dimmer > Zigbee info).
6. Restart Home Assistant.

Optional:

- Another light group, or presets added to scene_presets since: write the gallery again with [`build_gallery.py`](scripts/build_gallery.py). Run it on the file of the Scenes view alone, not on a whole dashboard. It only touches the end of the view.

  ```sh
  python3 build_gallery.py /config/custom_components/scene_presets/presets.json scenes-view.yaml --light light.my_room
  ```

- Pictures for the scenes of the room card: [`scene-thumbnails.yaml`](examples/scene-thumbnails.yaml). The images are in [`thumbnails/scene_presets/`](thumbnails/scene_presets/), named by preset ID ([`NOTICE.md`](thumbnails/scene_presets/NOTICE.md)).
- Colour circles that follow your picks: [setup](docs/controls.md#colour-circles-that-follow-your-picks).

## The scene list

| Action | Does |
| --- | --- |
| `room_scenes.capture` | creates a scene from the current state of the lights, adds it to `scenes.yaml` and to the list |
| `room_scenes.add`, `remove`, `rename`, `move` | edit the list, the scenes themselves are kept |
| `room_scenes.palette` | returns the colours of a scene or gallery preset, and the lights to put them on |

The card only shows scenes written in the dashboard YAML. `room_scenes` keeps the list in Home Assistant and feeds it to the card through auto-entities, so changes show up in about a second. A capture never touches the rest of `scenes.yaml`: the new file is read back before it replaces the old one, and nothing is written if something is off.

More in [`docs/room_scenes.md`](docs/room_scenes.md): options, swatch colours, the two card fixes, upgrading from 1.2.0 or earlier.

## More

- [Shuffle, Fade, sleep timer, dimmer buttons, colour circles](docs/controls.md)
- [Moving Hue lights from the bridge to ZHA](docs/bridge-to-zha.md): read it before you unpair the first light, the bridge deletes its part of every scene.
- [Scene list](SCENES.md)
- [Changelog](CHANGELOG.md)

## Compatibility and limits

- Runs on Home Assistant 2026.12.2 (container) with ZHA, 7 Hue lights and a Hue dimmer (RWL022). The tests run on 2026.12.3.
- The changes since 1.3.0 were run in a separate Home Assistant with fake lights, not on real lights yet.
- One list per installation, so one room card.
- The list of the move/rename panel uses two internals of the Home Assistant frontend, a frontend update can break it. The rest of the page doesn't depend on them.
- The colour circles read the recorder database directly: SQLite only.

## Tests

Every push runs hassfest, the HACS validation and the [tests](tests/): the actions of the component, the colour circle script on a small database, the example packages through Home Assistant's `check_config`, the 146 cards of the gallery, Shuffle, Fade and the dimmer on fake lights. To run them:

```sh
pip install -r requirements_test.txt
pytest
```

## Credits

| Project | License | Used for |
| --- | --- | --- |
| [Hypfer/hass-scene_presets](https://github.com/Hypfer/hass-scene_presets) | Apache-2.0 | gallery presets and images, `scene_presets.apply_preset` and its `shuffle` option |
| [Gh61/lovelace-hue-like-light-card](https://github.com/Gh61/lovelace-hue-like-light-card) | LGPL-2.1 | Hue-app-style card |
| [thomasloven/lovelace-auto-entities](https://github.com/thomasloven/lovelace-auto-entities) | MIT | feeding the card from `room_scenes` |
| [thomasloven/lovelace-card-mod](https://github.com/thomasloven/lovelace-card-mod) | MIT | colour glow of the Lights page, phone layout of the Scenes page (optional) |
| [Home Assistant](https://github.com/home-assistant/core) | Apache-2.0 | ZHA, light groups, scenes, native cards |

Their code is not redistributed here.

Written with the help of [Claude Code](https://claude.com/claude-code).

## License

MIT, see [`LICENSE`](LICENSE). Images in `thumbnails/scene_presets/` remain under Apache-2.0 ([`LICENSE`](thumbnails/scene_presets/LICENSE), [`NOTICE.md`](thumbnails/scene_presets/NOTICE.md)).
