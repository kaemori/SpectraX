import asyncio
import binascii
import json
from pathlib import Path

from js import HTMLButtonElement, document
from pyodide.ffi import create_proxy
from pyodide.ffi.wrappers import add_event_listener
from pyodide.ffi import JsException

from csharpshims.runtime import (
    generate_layer,
    load_packages,
    world_summary,
)
from csharpshims.generation import Environment
from csharpshims.run_settings import RunSettings, DEFAULT_PRESET
from csharpshims.state import WorldState
from csharpshims.unity_random import splitmix64
from csharpshims.vectors import Vector2
from terrain_renderer import TerrainRenderer

import gpu_fnl
import time

generation_console = document.getElementById("generation-console")


def consolelog(text, end="\n"):
    print(f"Python: {text}")
    generation_console.value += str(text) + end
    generation_console.scrollTop = generation_console.scrollHeight


PACKAGE = None
renderer = TerrainRenderer(window_size=(1200, 800), consolelog=consolelog)
settings_json = document.getElementById("settings-json")


async def handle_generate_start(_event):
    button: HTMLButtonElement = document.getElementById("run-btn")
    layer = int(document.getElementById("layer-select").value)
    seed = document.getElementById("seed").value or "FF0048"
    runsettings = document.getElementById("runsettings").value or DEFAULT_PRESET
    is_merc_run = document.getElementById("force-merc").checked
    force_modifier = document.getElementById("force-modifier").value or None
    season = document.getElementById("season-select").value

    button.disabled = True
    consolelog(f"Generating layer {layer+1}...")
    st = time.time()
    try:
        world = await generate_layer(
            PACKAGE,
            layer,
            seed=seed,
            runsettings=runsettings,
            is_merc_run=is_merc_run,
            force_modifier=force_modifier,
            season=season,
            _consolelog=consolelog,
        )
        renderer.set_world(world)
        consolelog("Done!")
    except Exception as error:
        consolelog(f"Generation failed: {error}. Check the developer console!")
        raise
    finally:
        consolelog(f"Completion in {time.time()-st:.2f}s")
        button.disabled = False


def update_json_from_preset(val):
    try:
        parsed = RunSettings.from_preset_str(val).settings
        formatted = json.dumps(parsed, indent=2, allow_nan=False)
    except (ValueError, TypeError, KeyError, OSError, EOFError, binascii.Error):
        return
    settings_json.value = formatted


def reject_nonstandard_constant(value):
    raise ValueError(f"{value} is not a valid JSON value")


def handle_runsettings_update(event):
    val = event.target.value or DEFAULT_PRESET
    update_json_from_preset(val)


def handle_json_update(event):
    try:
        settings = json.loads(
            event.target.value, parse_constant=reject_nonstandard_constant
        )
        if not isinstance(settings, dict):
            raise ValueError("settings must be a JSON object")
        preset = RunSettings(settings).to_preset_str()
    except (ValueError, TypeError):
        return
    document.getElementById("runsettings").value = preset


def show_initial_structure():
    width, height = 176, 200
    world = WorldState.create(
        biome_depth=0,
        width=width,
        height=height,
        chunk_width=width // 16,
        chunk_height=height // 16,
        run_settings=RunSettings.from_preset_str(DEFAULT_PRESET),
        random_state=splitmix64("hi, pwner!!"),
        _consolelog=consolelog,
    )
    env = Environment(world, load_packages())
    template = env.Resources.Load("Structures/BrickLoot")
    env.GenerateObjectAtPos(
        Vector2(world.half_width, world.half_height),
        template.GetComponent(env.Tilemap),
    )
    env.GenerateEntityAtPos(Vector2.one * 0.5 - Vector2.one, template)
    renderer.set_world(world)
    renderer.zoom = 15.26
    renderer.fit_to_window(_reset_zoom=False)


def setup():
    global PACKAGE
    import asyncio

    try:
        asyncio.run(gpu_fnl.noise(16, 16, 1337))
    except JsException as e:
        gpu_fnl._use_software = True
        consolelog(
            f"Warning: WebGPU is not enabled or usable. Falling back to software FastNoiseLite! ({e})"
        )

    button: HTMLButtonElement = document.getElementById("run-btn")
    button.innerText = "Generate world"
    button.disabled = False
    button.addEventListener("click", create_proxy(handle_generate_start))

    PACKAGE = load_packages()
    runsettings_input = document.getElementById("runsettings")
    add_event_listener(runsettings_input, "input", handle_runsettings_update)
    add_event_listener(settings_json, "input", handle_json_update)
    update_json_from_preset(DEFAULT_PRESET)
    document.getElementById("runsettings").value = DEFAULT_PRESET
    show_initial_structure()
    consolelog("Initialized!")


setup()
asyncio.ensure_future(renderer.run())
