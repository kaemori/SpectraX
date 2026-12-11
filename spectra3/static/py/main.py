import asyncio
import base64
import binascii
import json
from types import SimpleNamespace

import numpy as np
from js import HTMLButtonElement, Object, document, generateTerrain
from pyodide.ffi import create_proxy
from pyodide.ffi.wrappers import add_event_listener
from pyodide.ffi import JsException, to_js

import gpu_fnl

from csharpshims.runtime import generate_layer, load_packages
from csharpshims.generation import Environment
from csharpshims.run_settings import RunSettings, DEFAULT_PRESET
from csharpshims.state import WorldState
from csharpshims.unity_random import splitmix64
from csharpshims.vectors import Vector2
from terrain_renderer import TerrainRenderer

import time

generation_console = document.getElementById("generation-console")


def consolelog(text, end="\n"):
    print(f"Python: {text}")
    generation_console.value += str(text) + end
    generation_console.scrollTop = generation_console.scrollHeight


def world_from_worker_result(layer, result):
    width = int(result.width)
    height = int(result.height)
    return SimpleNamespace(
        biome_depth=layer,
        world_blocks=np.frombuffer(
            base64.b64decode(str(result.blocks)), dtype=np.uint16
        )
        .reshape((width, height))
        .copy(),
        world_entities=json.loads(str(result.entities)),
        debug_crosses=[],
    )


PACKAGE = None
MAIN_NOISE_READY = False
renderer = TerrainRenderer(window_size=(1200, 800), consolelog=consolelog)
settings_json = document.getElementById("settings-json")


async def ensure_main_noise_ready():
    global MAIN_NOISE_READY
    if MAIN_NOISE_READY:
        return
    try:
        await gpu_fnl.noise(16, 16, 1337)
    except JsException as error:
        gpu_fnl._use_software = True
        consolelog(
            f"Warning: WebGPU is not enabled or usable. Falling back to software FastNoiseLite! ({error})"
        )
    MAIN_NOISE_READY = True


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
        if document.getElementById("multiworker-generation").checked:
            has_snapshot = False

            def render_snapshot(result):
                nonlocal has_snapshot
                world = world_from_worker_result(layer, result)
                if has_snapshot:
                    renderer.update_world(world)
                else:
                    renderer.set_world(world)
                    has_snapshot = True

            render_snapshot_proxy = create_proxy(render_snapshot)
            try:
                result = await generateTerrain(
                    to_js(
                        {
                            "layer": layer,
                            "seed": seed,
                            "runsettings": runsettings,
                            "is_merc_run": is_merc_run,
                            "force_modifier": force_modifier or "",
                            "season": season,
                        },
                        dict_converter=Object.fromEntries,
                    ),
                    render_snapshot_proxy,
                )
            finally:
                render_snapshot_proxy.destroy()
            world = world_from_worker_result(layer, result)
            if has_snapshot:
                renderer.update_world(world)
            else:
                renderer.set_world(world)
        else:
            await ensure_main_noise_ready()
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
        biome_depth=4,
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
