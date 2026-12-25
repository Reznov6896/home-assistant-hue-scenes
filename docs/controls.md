# Shuffle, Fade, sleep timer, dimmer, colour circles

## Shuffle, Fade, sleep timer

On a new install, set the Fade interval and transition once (10 s and 2 s are a good start): they begin at the minimum, then Home Assistant keeps them.

- The last scene or preset applied **from the UI** is stored (`input_text.last_applied_scene`); applying a scene also stops Fade.
- Shuffle and Fade ask `room_scenes.palette` for the colours of that scene, and apply them to the lights listed under `room_scenes: lights:`. A scene without known colours (made by another integration, for example) leaves the lights alone and stops Fade.
- Fade starts with every light. After that it leaves alone the lights you turn off, and stops when they are all off. It is off after a restart.
- Shuffle and Fade keep the brightness set by hand.
- Sleep timer: the slider counts down; after a restart it is back to 0 and only a user action starts it.

## Dimmer switch

The Hue dimmer (RWL022) has no button entity under ZHA: presses arrive as `zha_event` (`on_short_release`, `off_long_release`, `step`…).

| Button | Short press | Long press |
| --- | --- | --- |
| Up | 3 warm whites: 2000 K 50 %, 2000 K 100 %, 2500 K 100 % | all off |
| Down | 3 cool whites: 6500 K 50 %, 6500 K 100 %, 4000 K 100 % | reserved |
| + / − | brightness ±12 %, light by light | reserved |

The cycle looks at the actual light state. Lights off → step 1; > 30 min since last press → step 1 (step 2 if already there); presses within 10 s → next step. Long press is detected on release (the dimmer classifies it).

## Colour circles that follow your picks

The colour dialog of a light shows 8 circles. Here they follow the last 8 colours picked by hand, on the dashboard or in the app. Scenes, scripts, automations and remotes are left out, and so are whites (colour temperature). Until 8 colours have been picked, Home Assistant's default circles fill the rest. The recorder forgets picks after 10 days by default (`purge_keep_days`), so the colours already in the circles stay there until newer ones push them out.

- [`scripts/favorite_colors.py`](../scripts/favorite_colors.py) reads the picks in the recorder database (SQLite) and writes the circles through the websocket API. It runs inside Home Assistant as a `shell_command`.
- [`examples/favorite-colors-package.yaml`](../examples/favorite-colors-package.yaml): the command, and an automation that runs it 10 s after the last pick.
- Setup: copy the script to `/config/scripts/`, put a long-lived access token (profile > Security) in `/config/.favorite_colors_token`, list your lights in the package. Picks count across all listed lights, and every listed light gets the same 8 colours.
- `--dry-run` shows what would be written; `--reset` puts the default circles back (turn the automation off first).
