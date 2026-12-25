# Moving Hue lights from the bridge to ZHA

- Export scenes before unpairing the first light. When a light leaves the bridge, the bridge deletes its part of every scene; only the scene palette remains, and scenes can then only be rebuilt from it.
- Removing a light in the app does not reset it. Reset procedure: dimmer held close to the light, Up + Down pressed ~10 s until the light blinks.
- Pair close to the coordinator (~30 cm), then move the light back; mains-powered lights then act as routers.
- Dimmer: reset by removing the battery ~30 s; after pairing, run *Reconfigure* in ZHA to create the button bindings.
- In `scenes.yaml`, `brightness_pct` is silently ignored and makes multicolour scenes converge to one colour, so use `brightness` (0–255). A scene `id:` binds it to the entity registry: changing it leaves a ghost and the scene comes back with a `_2` suffix.
- Hue app scene images belong to Signify and are not served by the bridge (both APIs checked): none in this repo.
