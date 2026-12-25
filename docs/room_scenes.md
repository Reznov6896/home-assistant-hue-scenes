# The `room_scenes` component

The card only displays the scenes written in the dashboard YAML. `room_scenes` keeps the list in Home Assistant's storage (`.storage/room_scenes`) and publishes it as the `list` attribute of `sensor.room_scenes_list`, in the card's format (`entity`, `title`, `icon`, `color`); auto-entities injects it into the card's `scenes` parameter. Changes show up in about a second, without a page reload. A `rows` attribute provides ready-made rows for the management list.

| Action | Does |
| --- | --- |
| `room_scenes.add` | add an existing scene, at the end or at a position; if it's already in the list, only what you give changes |
| `room_scenes.remove` | remove it from the list (the scene itself is kept) |
| `room_scenes.rename` | change the displayed title |
| `room_scenes.move` | move it (0 = top) |
| `room_scenes.capture` | create a scene from the exact current light states (on/off, brightness, and the white temperature or the xy colour, whichever the light is set to), add it to `scenes.yaml` without touching the rest of the file, reload scenes, add it to the list under the entity_id Home Assistant gave it |
| `room_scenes.palette` | return the xy colours of a `scenes.yaml` scene or a gallery preset, and the lights to put them on (used by Shuffle and Fade) |

## Options

All of them go under `room_scenes:` in `configuration.yaml`, and all are optional.

| Key | Does |
| --- | --- |
| `lights` | the lights saved by a capture and used by Shuffle and Fade. Without it, the lights imported from an old `room_scenes.json`, or none on a new install |
| `group` | a light group that must never be saved in a capture. Groups that list their members are left out anyway |
| `manage_select` | the dropdown of the move/rename panel, `input_select.room_scenes_manage` by default |

## Writing to `scenes.yaml`

The new scene follows the layout of the file (indented list, `[{...}]`, Windows line endings, empty file). The result is read back before the file is replaced: if it isn't exactly the old scenes plus the new one, nothing is written and the capture fails with the reason. A file that Home Assistant can't read, or that is an `!include`, is left alone.

## Unreachable lights

A light that is unavailable is left out of the capture, with a warning in the log. If none is reachable, the capture fails.

## Swatch colour

An added or captured scene gets the dominant hue of its lights that are on (weighted by number of lights × brightness), at full saturation. A single-colour scene gets a solid 400 × 400 image, attached through a package file the component writes itself, `packages/room_scenes_tiles.yaml`. Hand-made images are never overwritten; incomplete swatches are fixed at startup.

## Select row

In the move/rename panel, tapping a row must select the scene, not activate it. The native scene row always activates (its button ignores the configured action), and the `button` row loses the scene picture. [`scene-select-row.js`](../custom_components/room_scenes/www/scene-select-row.js) rebuilds the native row (picture + button) and only changes what the button does.

## Card fixes outside the HACS folder

Two bugs of `hue-like-light-card`, the second one is fixed in the card since v1.12.0:

1. Phone layout: below 450 px the lights row of the card's dialog sticks to the bottom of the screen, far from its title.
2. `TypeError` on close, before v1.12.0: closing the dialog with browser back. On newer versions this part of the fix has nothing to do.

HACS replaces `www/community/` on every update, so a fix written there disappears. [`hue-card-fixes.js`](../custom_components/room_scenes/www/hue-card-fixes.js) comes with `room_scenes` and patches the card when it loads. To check it, type `window.__hueCardFixes` in the browser console. To remove it, take the file out of `JS_FILES` in `custom_components/room_scenes/__init__.py`.

## Upgrading from 1.2.0 or earlier

Back up `custom_components/room_scenes/room_scenes.json` first. The list used to live in that file, so copying the folder over replaced it. On first start, 1.3.0 imports it into `.storage/room_scenes`, lights included, and renames it to `room_scenes.json.imported`: that copy stays as a backup and is never read again, and nothing is imported if `.storage/room_scenes` already exists. 1.3.0 no longer ships a `room_scenes.json`, so copying the new folder over the old one keeps yours; if you delete the folder first, put the file back in it before restarting. If you had edited the `GROUP_ENTITY` or `MANAGE_SELECT_ENTITY` constants in `__init__.py`, set `group:` and `manage_select:` instead: they are gone, and a group that does not list its members would end up in your captures.
