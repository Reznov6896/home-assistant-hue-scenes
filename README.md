# Philips Hue scenes in Home Assistant without the Hue Bridge (ZHA)

Philips Hue lights in Home Assistant over Zigbee (ZHA), without the Hue Bridge: two dashboard pages replace the Hue app, with 137 Hue-style scene presets, your own scenes captured from the current lights, Fade and Shuffle dynamic scenes, a sleep timer and the Hue dimmer switch. No bridge, no account, no cloud.

> Configuration and a small custom component (`room_scenes`) to adapt to your own lights, not a one-click integration.

![Scenes page: room card with the scene list, light controls and the preset gallery](screenshots/scenes.png)

![Architecture: Hue lights and dimmer on ZHA, room_scenes, scene_presets and the two dashboard pages](architecture.svg)

<details>
<summary>More screenshots (the UI in the screenshots is French; the dark theme with a pure black background is a custom one, not part of this repo)</summary>

| | |
| --- | --- |
| ![Controls and management](screenshots/scenes-page-1.jpg) | ![Add / capture](screenshots/manage-add-capture.jpg) |
| ![Room card](screenshots/room-card.jpg) | ![Lights page](screenshots/lights.png) |
| ![Gallery 1](screenshots/scenes-page-2.jpg) | ![Gallery 2](screenshots/scenes-page-3.jpg) |

</details>

## Features

| Hue app | Here | Provided by |
| --- | --- | --- |
| Lights on/off, brightness, colour | **Lights** page: one tile per light + the group; a lit light tints its tile with its real colour | native HA cards + `card-mod` (optional) |
| Scene gallery | 137 presets in 20 categories; hold = colours shuffled across lights | `scene_presets` |
| Own scenes, save current state | Hue-app-style room card + panels to add, capture, rename, move, remove, folded behind a menu | `hue-like-light-card` + **`room_scenes`** (this repo) |
| Dynamic scenes | **Fade** (colours rotate, interval 3–60 s, transition 0.5–10 s) and **Shuffle**, with the colours of any captured scene or gallery preset | scripts + **`room_scenes`** (this repo) |
| Dimmer switch | 4 buttons mapped to automations | automations (this repo) |
| Sleep timer | 1–120 min | script + automation (this repo) |
| Colour circles of the light dialog | follow your last 8 picked colours | script + automation (this repo) |

Not replaced: Hue Sync (screen sync). Full scene list: [SCENES.md](SCENES.md).

## Requirements

- Home Assistant with ZHA and a Zigbee coordinator; Hue lights and dimmer reset and paired directly
- HACS: [hue-like-light-card](https://github.com/Gh61/lovelace-hue-like-light-card), [auto-entities](https://github.com/thomasloven/lovelace-auto-entities), [scene_presets](https://github.com/Hypfer/hass-scene_presets); optional: [card-mod](https://github.com/thomasloven/lovelace-card-mod) for the colour glow of the Lights page and the phone layout fixes of the Scenes page
- Pillow and PyYAML (bundled with Home Assistant)
- `scene: !include scenes.yaml` in `configuration.yaml` (the default) for capture
- Recorder on SQLite (the default) for the colour circles

## Installation

1. Copy [`custom_components/room_scenes/`](custom_components/room_scenes/) to your config folder, or add this repository to HACS as a custom repository (type Integration), which installs that folder only. It brings the two JavaScript files of the Scenes page with it, there is no dashboard resource to add. Then add to `configuration.yaml`:

   ```yaml
   room_scenes:
     lights:              # the lights `capture` saves, and Shuffle and Fade use
       - light.living_room_1
       - light.living_room_2
     group: light.living_room_all   # optional: never saved in a capture
   ```

   Every key is optional. Light groups that list their members are left out of a capture even without `group`. `manage_select` changes the dropdown of the move/rename panel (default `input_select.room_scenes_manage`). Without `lights:`, capture uses the lights imported from an old `room_scenes.json` (see the upgrade note below), or none on a new install.
2. Enable packages (`packages: !include_dir_named packages` under `homeassistant:`): the component writes its solid-tile attachments there.
3. Copy to `packages/`: [`scene-list-package.yaml`](examples/scene-list-package.yaml) (light group, dropdowns, sync automation), [`management-package.yaml`](examples/management-package.yaml) (panel scripts), [`effects-package.yaml`](examples/effects-package.yaml) (Shuffle, Fade, sleep timer), optionally [`dimmer-package.yaml`](examples/dimmer-package.yaml).
4. Start from [`examples/scenes-view.yaml`](examples/scenes-view.yaml) and [`examples/lights-view.yaml`](examples/lights-view.yaml), then restart Home Assistant. The Scenes page folds the Fade and sleep timer settings and the management panels behind tiles; their toggles are `input_boolean` helpers defined in the packages. Its `card_mod:` blocks fit it to a phone: preset names on two lines instead of cut with "...", management tiles without icons below 600 px, a taller room card with a thicker brightness slider.
5. Optional thumbnails: [`thumbnails/scene_presets/`](thumbnails/scene_presets/) holds the gallery images of scene_presets (Hypfer, Apache-2.0), part of them re-rendered at higher quality; see [`NOTICE.md`](thumbnails/scene_presets/NOTICE.md). [`thumbnails/solid-tiles/`](thumbnails/solid-tiles/) holds solid tiles generated by `room_scenes`. Attaching them: [`examples/scene-thumbnails.yaml`](examples/scene-thumbnails.yaml). Images added inside the scene_presets integration folder are overwritten by HACS updates.
6. Optional: colour circles that follow your picks, see [below](#colour-circles-that-follow-your-picks).

## `room_scenes` component

The card only displays the scenes written in the dashboard YAML. `room_scenes` keeps the list in Home Assistant's storage (`.storage/room_scenes`) and publishes it as the `list` attribute of `sensor.room_scenes_list`, in the card's format (`entity`, `title`, `icon`, `color`); auto-entities injects it into the card's `scenes` parameter. Changes show up in about a second, without a page reload. A `rows` attribute provides ready-made rows for the management list.

| Service | Action |
| --- | --- |
| `room_scenes.add` | add an existing scene, at the end or at a position; if it's already in the list, only what you give changes |
| `room_scenes.remove` | remove it from the list (the scene itself is kept) |
| `room_scenes.rename` | change the displayed title |
| `room_scenes.move` | move it (0 = top) |
| `room_scenes.capture` | create a scene from the exact current light states (on/off, xy colour, brightness), add it to `scenes.yaml` without touching the rest of the file, reload scenes, add it to the list under the entity_id Home Assistant gave it |
| `room_scenes.palette` | return the xy colours of a `scenes.yaml` scene or a gallery preset, and the lights to put them on (used by Shuffle and Fade) |

**Writing to `scenes.yaml`.** The new scene follows the layout of the file (indented list, `[{...}]`, Windows line endings, empty file). The result is read back before the file is replaced: if it isn't exactly the old scenes plus the new one, nothing is written and the capture fails with the reason. A file that Home Assistant can't read, or that is an `!include`, is left alone.

**Unreachable lights.** A light that is unavailable is left out of the capture, with a warning in the log. If none is reachable, the capture fails.

**Swatch colour.** An added or captured scene gets the dominant hue of its lights that are on (weighted by number of lights × brightness), at full saturation. Additive mixing was rejected: it washes multicolour scenes out to near white. For a single-colour scene, an icon with a colour shows a white dot (the card paints icons white), so the component generates a 400 × 400 solid image and attaches it via a package file it writes itself. Hand-made images are never overwritten; incomplete swatches are fixed at startup.

**`force_update=True` is required.** The component rebuilds its attributes from a list it mutates in place; Home Assistant compared old and new state, found them equal (same objects) and silently dropped the update.

**Select row.** In the move/rename panel, tapping a row must select the scene, not activate it. The native scene row always activates (its button ignores the configured action), and the `button` row loses the scene picture. [`scene-select-row.js`](custom_components/room_scenes/www/scene-select-row.js) rebuilds the native row (picture + button) and only changes what the button does.

**Upgrading from 1.2.0 or earlier.** Back up `custom_components/room_scenes/room_scenes.json` first. The list used to live in that file, so copying the folder over replaced it. On first start, 1.3.0 imports it into `.storage/room_scenes`, lights included, and renames it to `room_scenes.json.imported`: that copy stays as a backup and is never read again, and nothing is imported if `.storage/room_scenes` already exists. 1.3.0 no longer ships a `room_scenes.json`, so copying the new folder over the old one keeps yours; if you delete the folder first, put the file back in it before restarting. If you had edited the `GROUP_ENTITY` or `MANAGE_SELECT_ENTITY` constants in `__init__.py`, set `group:` and `manage_select:` instead: they are gone, and a group that does not list its members would end up in your captures.

## Card fixes outside the HACS folder

Two bugs of `hue-like-light-card`, the second one is fixed in the card since v1.12.0:

1. **Phone layout**: below 450 px the card positions the lights row 30 px from the bottom of its dialog, through a class it sets permanently; at that width HA opens dialogs fullscreen, so the row sticks to the bottom of the screen. Measured with the rule forced on desktop: scenes→lights gap 17 px → −167 px, back to 17 px with the fix.
2. **`TypeError` on close** (before v1.12.0): closing the dialog with browser back called `close()` on an element that had no such method. On newer versions this part of the fix has nothing to do.

HACS replaces `www/community/` on every update, so a fix written there disappears silently. [`hue-card-fixes.js`](custom_components/room_scenes/www/hue-card-fixes.js) comes with `room_scenes` and patches the card at load time: CSS added to the card's stylesheet and in `firstUpdated`, and `close()` **wrapped** (original first, author's `onDialogClose()` fallback only on failure). Patching `connectedCallback` after `customElements.define()` has no effect (lifecycle callbacks are read once at registration). Check: `window.__hueCardFixes` in the console. Rollback: take the file out of `JS_FILES` in `custom_components/room_scenes/__init__.py`.

## Shuffle, Fade, sleep timer

- The last scene or preset applied **from the UI** is stored (`input_text.last_applied_scene`); applying a scene also stops Fade.
- Shuffle and Fade ask `room_scenes.palette` for the colours of that scene, and apply them to the lights listed under `room_scenes: lights:`. A scene without known colours (made by another integration, for example) leaves the lights alone and stops Fade.
- Fade is a script loop with an adjustable delay: an automation's time-pattern trigger cannot read a helper. Shuffle keeps the brightness set by hand.
- Sleep timer: the slider counts down; after a restart it is back to 0 and only a user action starts it.

## Colour circles that follow your picks

The colour dialog of a light shows 8 circles. Here they follow the last 8 colours picked by hand, on the dashboard or in the app. Scenes, scripts, automations and remotes are left out, and so are whites (colour temperature). Until 8 colours have been picked, Home Assistant's default circles fill the rest. The recorder forgets picks after 10 days by default (`purge_keep_days`), so the colours already in the circles stay there until newer ones push them out.

- [`scripts/favorite_colors.py`](scripts/favorite_colors.py) reads the picks in the recorder database (SQLite) and writes the circles through the websocket API. It runs inside Home Assistant as a `shell_command`.
- [`examples/favorite-colors-package.yaml`](examples/favorite-colors-package.yaml): the command, and an automation that runs it 10 s after the last pick.
- Setup: copy the script to `/config/scripts/`, put a long-lived access token (profile > Security) in `/config/.favorite_colors_token`, list your lights in the package. Picks count across all listed lights, and every listed light gets the same 8 colours.
- `--dry-run` shows what would be written; `--reset` puts the default circles back (turn the automation off first).

## Dimmer switch

The Hue dimmer (RWL022) has no button entity under ZHA: presses arrive as `zha_event` (`on_short_release`, `off_long_release`, `step`…).

| Button | Short press | Long press |
| --- | --- | --- |
| Up | 3 warm whites: 2000 K 50 %, 2000 K 100 %, 2500 K 100 % | all off |
| Down | 3 cool whites: 6500 K 50 %, 6500 K 100 %, 4000 K 100 % | reserved |
| + / − | brightness ±12 %, light by light | reserved |

The cycle is decided on the **actual** light state, not a counter (a counter stayed at 0 after the lights were turned off another way). Lights off → step 1; > 30 min since last press → step 1 (step 2 if already there); presses within 10 s → next step. The last-press time is a separate `input_datetime`: setting an entity to its current value does not update `last_updated`. Long press is detected on release (the dimmer classifies it).

## Migration notes (bridge → ZHA)

- **Export scenes before unpairing the first light.** When a light leaves the bridge, the bridge deletes its part of every scene; only the scene palette remains, and scenes can then only be rebuilt from it.
- **Removing a light in the app does not reset it.** Reset procedure: dimmer held close to the light, Up + Down pressed ~10 s until the light blinks.
- **Pair close to the coordinator** (~30 cm), then move the light back; mains-powered lights then act as routers.
- **Dimmer**: reset by removing the battery ~30 s; after pairing, run *Reconfigure* in ZHA to create the button bindings.
- **Scenes in `scenes.yaml`**: `brightness_pct` is silently ignored and makes multicolour scenes converge to one colour: use `brightness` (0–255). A scene `id:` binds it to the entity registry: changing it leaves a ghost and the scene comes back with a `_2` suffix.
- **Hue app scene images** belong to Signify and are not served by the bridge (both APIs checked): none in this repo.

## Compatibility and limits

- Built on Home Assistant 2026.12.2 (container) with ZHA, 7 Hue lights and a Hue dimmer (RWL022). The automated tests run against Home Assistant 2026.10.4, the version of the latest `pytest-homeassistant-custom-component`. The component's changes since 1.3.0 are covered by those tests; they have not run on the original installation yet.
- One list per installation: `room_scenes` drives one room card. A second room would need a modified copy of the component (another domain and sensor name).
- `scene-select-row.js` rebuilds HA's native scene row from two internals (`hui-generic-entity-row`, `ha-button`), not a public API; a frontend update can break it. Only the list of the move/rename panel uses it.
- `hue-card-fixes.js` targets `hue-like-light-card` as it is today; if the card changes its dialog, the fixes stop applying (nothing breaks, `window.__hueCardFixes` shows which hooks are in place).
- `favorite_colors.py` reads the recorder database directly: SQLite only, not MariaDB or PostgreSQL.
- Not replaced: Hue Sync (screen sync).

## Checks

Every push runs [hassfest](https://github.com/home-assistant/actions) and the [HACS validation](https://github.com/hacs/action), and the tests in [`tests/`](tests/): the component's services in a Home Assistant test instance, the colour circle script on a small recorder database, and the example packages through Home Assistant's own `check_config`, with Shuffle and Fade run for real on fake lights. Markdown, links, YAML and the JavaScript syntax are checked too. To run the tests locally:

```sh
pip install -r requirements_test.txt
pytest
```

What changed between versions is in [`CHANGELOG.md`](CHANGELOG.md).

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
