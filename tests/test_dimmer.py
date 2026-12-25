"""The dimmer package, driven by the events ZHA sends. The lights come from the group, whatever they are called."""
from pathlib import Path

import pytest
import yaml
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import async_mock_service

PACKAGE = yaml.safe_load(
    (Path(__file__).resolve().parents[1] / "examples" / "dimmer-package.yaml").read_text(encoding="utf-8"))
GROUP = "light.living_room_all"
LIGHTS = ["light.sofa", "light.shelf"]


@pytest.fixture
async def press(hass, tmp_path):
    """Sends one press; returns the light calls so far as (action, lights, data)."""
    hass.config.config_dir = str(tmp_path)
    hass.states.async_set(GROUP, "off", {"entity_id": LIGHTS})
    for domain in ("input_number", "input_datetime", "automation"):
        assert await async_setup_component(hass, domain, {domain: PACKAGE[domain]})
    await hass.async_block_till_done()
    on = async_mock_service(hass, "light", "turn_on")
    off = async_mock_service(hass, "light", "turn_off")

    async def _press(command, *args):
        hass.bus.async_fire("zha_event", {"device_ieee": "<dimmer IEEE>", "command": command, "args": list(args)})
        await hass.async_block_till_done()
        return [(c.service, c.data["entity_id"], {k: v for k, v in c.data.items() if k != "entity_id"})
                for c in [*on, *off]]

    return _press


async def test_up_cycles_the_warm_whites(press):
    for _ in range(3):
        calls = await press("on_short_release")
    assert [c[1] for c in calls] == [LIGHTS] * 3
    assert [(c[2]["color_temp_kelvin"], c[2]["brightness_pct"]) for c in calls] == [(2000, 50), (2000, 100), (2500, 100)]


async def test_down_cycles_the_cool_whites(press):
    for _ in range(3):
        calls = await press("off_short_release")
    assert [c[1] for c in calls] == [LIGHTS] * 3
    assert [(c[2]["color_temp_kelvin"], c[2]["brightness_pct"]) for c in calls] == [(6500, 50), (6500, 100), (4000, 100)]


async def test_a_long_press_up_turns_everything_off(press):
    assert await press("on_long_release") == [("turn_off", LIGHTS, {})]


@pytest.mark.parametrize(("direction", "step"), [(0, 12), (1, -12)])
async def test_plus_and_minus_reach_each_light(press, direction, step):
    assert await press("step", direction, 30, 9) == [("turn_on", LIGHTS, {"brightness_step_pct": step})]
