import asyncio
import base64
import binascii
import json
from types import SimpleNamespace

import numpy as np
from js import Object, document, JSgenerateTerrain
from pyodide.ffi import create_proxy
from pyodide.ffi.wrappers import add_event_listener
from pyodide.ffi import JsException, to_js

import gpu_fnl

from csharpshims.runtime import _generate_layer_singlethread, load_packages
from csharpshims.generation import Environment
from csharpshims.run_settings import RunSettings, DEFAULT_PRESET
from csharpshims.state import WorldState, WorldEntity
from csharpshims.unity_random import splitmix64
from csharpshims.vectors import Vector2
from terrain_renderer import TerrainRenderer

import time

LAYERS = list(range(1, 12))
LAYER_NAMES = [
    "Gravel Lands",
    "Deeper Gravel Lands",
    "Dried Desert",
    "Wasteland",
    "Overgrown Depths",
    "Frozen Chasm",
    "Fungal Pools",
    "Crystalline Hollow",
    "Geothermal Vents",
    "WHERE WE MUST REACH",
    "CRIMSON ASCENT",
]
AFFILIATIONS = {
    "BioContainer": 0,
    "Lifepod": 0,
    "LifepodCollapsed": 0,
    "LifepodStart": 0,
    "Special/EndLab": 0,
    "Special/TutorialStructure": 0,
    "Structures/BlueHeartCont": 9,
    "Structures/BrickLoot": 4,
    "Structures/ChipSite": 0,
    "Structures/CratePod": 0,
    "Structures/CrystalSpawnPlatform": 7,
    "Structures/LongCorridor": 7,
    "Structures/MedicalBuilding": 2,
    "Structures/MiniPod": 0,
    "Structures/RestSpot": 8,
    "Structures/SteelBridge": 2,
    "Structures/SteelThing": 0,
    "Structures/WoodCross": 0,
    "Structures/WoodHorizontal": 0,
}

LAYER_SELECT = None
STRUCTURE_SELECT = None

RUNTIME_PACKAGES = None
MAIN_NOISE_READY = False
EVENT_PROXIES = []

renderer = TerrainRenderer(window_size=(1200, 800))

generation_console = document.getElementById("generation-console")
generation_button = document.getElementById("run-btn")
layer_dropdown = document.getElementById("layer-select")
seed_input = document.getElementById("seed")
runsettings_json = document.getElementById("settings-json")
runsettings_field = document.getElementById("runsettings")
merc_run_checkbox = document.getElementById("force-merc")
forced_modifier_dropdown = document.getElementById("force-modifier")
season_dropdown = document.getElementById("season-select")
multiworker_generation_checkbox = document.getElementById("multiworker-generation")

structure_dropdown = document.getElementById("structure-select")
block_chance_field = document.getElementById("block-chance")


mode_toggler = document.getElementById("mode-toggler")
layer_section = document.getElementById("layer-mode")
structure_section = document.getElementById("structure-mode")
on_layer = True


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


async def _generate_layer_multiworker(
    layer, seed, runsettings, forced_merc, forced_modifier, season
):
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
        result = await JSgenerateTerrain(
            to_js(
                {
                    "layer": layer,
                    "seed": seed,
                    "runsettings": runsettings,
                    "is_merc_run": forced_merc,
                    "force_modifier": forced_modifier or "",
                    "season": season,
                },
                dict_converter=Object.fromEntries,
            ),
            render_snapshot_proxy,
        )
    finally:
        render_snapshot_proxy.destroy()
    return world_from_worker_result(layer, result)


async def generate_layer(layer):
    seed = seed_input.value or "FF0048"
    runsettings = runsettings_field.value or DEFAULT_PRESET
    forced_merc = merc_run_checkbox.checked
    forced_modifier = forced_modifier_dropdown.value or None
    season = season_dropdown.value

    generation_button.disabled = True
    consolelog(f"Generating layer {layer+1}...")
    st = time.time()
    try:
        if multiworker_generation_checkbox.checked:
            world = await _generate_layer_multiworker(
                layer=layer,
                seed=seed,
                runsettings=runsettings,
                forced_merc=forced_merc,
                forced_modifier=forced_modifier,
                season=season,
            )
        else:
            await ensure_main_noise_ready()
            world = await _generate_layer_singlethread(
                RUNTIME_PACKAGES,
                layer,
                seed=seed,
                runsettings=runsettings,
                is_merc_run=forced_merc,
                force_modifier=forced_modifier,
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
        generation_button.disabled = False


async def on_generate_pressed(_event):
    if on_layer:
        await generate_layer(int(layer_dropdown.value))
    else:
        structure = structure_dropdown.value
        layer = AFFILIATIONS[structure]
        world = return_world_with_structure(structure, layer=layer)
        print(world.world_entities)
        renderer.set_world(world)
        renderer.fit_to_window(_reset_zoom=False)


def update_json_from_preset(val):
    try:
        parsed = RunSettings.from_preset_str(val).settings
        formatted = json.dumps(parsed, indent=2, allow_nan=False)
    except (ValueError, TypeError, KeyError, OSError, EOFError, binascii.Error):
        return
    runsettings_json.value = formatted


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
    runsettings_field.value = preset


def return_world_with_structure(structure_name, layer=0):
    structure = RUNTIME_PACKAGES["structures"][structure_name]
    print(structure)
    root_tilemap = (
        next(
            t
            for t in structure["tilemaps"]
            if t["is_root"] or t.get("child_index", -1) == 0
        )
        if isinstance(structure["tilemaps"], list)
        else structure["tilemaps"]
    )
    _shortlist = root_tilemap["tiles"]
    tile_origin = root_tilemap.get("origin", {})
    structure_tilemap = np.array(_shortlist)
    x = structure_tilemap[:, 0].astype(int)
    y = structure_tilemap[:, 1].astype(int)
    b = structure_tilemap[:, 2]
    x_norm = x - x.min()
    y_norm = y - y.min()
    world_blocks = np.zeros((x_norm.max() + 1, y_norm.max() + 1), dtype=b.dtype)
    world_blocks[x_norm, y_norm] = b

    structure_entities = structure["entities"]
    world_entities = []
    for entity in structure_entities:
        assetpath = entity["assetpath"]
        position = (
            entity["position"]["x"]
            - tile_origin.get("x", 0)
            - world_blocks.shape[0] / 2
            - 1,
            entity["position"]["y"]
            - tile_origin.get("y", 0)
            - world_blocks.shape[1] / 2
            - 1,
        )
        rotation = entity["rotation_deg"]
        nbt = {}
        if entity["length"] != -1:
            nbt["height"] = entity["length"]
        _raw_scale = entity["scale"]
        scale = (_raw_scale["x"], _raw_scale["y"], _raw_scale["z"])
        entity = WorldEntity(
            assetpath=assetpath,
            position=position,
            rotation=rotation,
            is_flipped=False,
            nbt=nbt,
            scale=scale,
        )
        world_entities.append(entity)

    world = WorldState.create(
        biome_depth=layer,
        world_blocks=world_blocks,
        world_entities=world_entities,
        _consolelog=consolelog,
    )
    return world


def show_initial_structure():
    world = return_world_with_structure("Structures/MedicalBuilding", layer=2)
    print(world.world_entities, world.world_blocks)
    renderer.set_world(world)
    renderer.fit_to_window(_reset_zoom=False)


def toggle_layer_structure(_event):
    global on_layer
    on_layer = not on_layer
    layer_section.hidden = not on_layer
    structure_section.hidden = on_layer
    mode_toggler.textContent = "Structure" if on_layer else "Layer"


def set_dropdown_content(dropdown, content):
    options = []
    for value, label in content:
        option = document.createElement("option")
        option.value = value
        option.textContent = label
        options.append(option)
    dropdown.replaceChildren(*options)


def setup():
    global RUNTIME_PACKAGES, LAYER_SELECT, STRUCTURE_SELECT
    LAYER_SELECT = [
        (str(index), f"{layer} ({name})")
        for index, (layer, name) in enumerate(zip(LAYERS, LAYER_NAMES))
    ]
    # with open("structures.pkg", "r", encoding="utf-8") as package_files:
    #     STRUCTURE_SELECT = [
    #         (f"S{name}", name)
    #         for name, specs in json.load(package_files)["structures"].items()
    #         if specs["tilemaps"]
    #     ]
    with open("structures.pkg", "r", encoding="utf-8") as package_files:
        a = json.load(package_files)["structures"]
        STRUCTURE_SELECT = [
            (name, name) for name, specs in a.items() if specs["tilemaps"]
        ]
        print(a["Structures/BrickLoot"])
    print(LAYER_SELECT)
    print(STRUCTURE_SELECT)

    renderer.consolelog = consolelog
    generation_button.innerText = "Generate world"
    generation_button.disabled = False
    generation_button.addEventListener("click", create_proxy(on_generate_pressed))

    RUNTIME_PACKAGES = load_packages()
    add_event_listener(runsettings_field, "input", handle_runsettings_update)
    add_event_listener(runsettings_json, "input", handle_json_update)
    mode_toggler.addEventListener("click", create_proxy(toggle_layer_structure))
    runsettings_field.value = DEFAULT_PRESET
    update_json_from_preset(DEFAULT_PRESET)

    set_dropdown_content(layer_dropdown, LAYER_SELECT)
    set_dropdown_content(structure_dropdown, STRUCTURE_SELECT)

    show_initial_structure()
    consolelog("Initialized!")


setup()
asyncio.ensure_future(renderer.run())
