import asyncio
import math
import random
from types import SimpleNamespace

import numpy as np

from .state import WorldEntity
from .unity import Math, Mathf, Plaything, RandomShim, make_unity_engine
from .vectors import Vector2, Vector3
from .fast_noise_lite import FastNoiseLite
from .unity_random import xs_range_ambig, xs_range_float, xs_range_int, xs_value

_CRYSTAL_ASSETS = {
    "crystalsmall",
    "crystalmassive",
    "crystalbig",
    "crystalmini",
    "crystalmedium",
}
_CRYSTAL_ENTITY_SPAWNOFFSET = {
    "crystalsmall": 1,
    "crystalmassive": 10,
    "crystalbig": 4,
    "crystalmini": 0,
    "crystalmedium": 2,
}
_CRYSTAL_EFFECTS = (
    ("crystalirradiated", 4),
    ("crystalfragile", 20),
    ("crystalgravity", 10),
    ("crystalelectric", 4),
    ("crystalburning", 8),
    ("crystaltemperature", 8),
    ("crystalseptic", 6),
    ("crystalunstable", 10),
    ("crystalmimic", 8),
    ("crystalteleport", 10),
    ("crystaldripping", 8),
    ("crystalkinetic", 10),
    ("crystalemp", 5),
    ("crystalblinding", 3),
    ("crystalmetamorphic", 16),
    ("crystalhealing", 12),
    ("crystalshy", 8),
)
_CHIP_BY_DEPTH = {
    1: "regenerationchip",
    2: "capacitorchip",
    3: "swapchip",
    4: "rejuvenationchip",
    6: "aichip",
    8: "kineticchip",
}
_LIQUID_REGISTRY = [
    "water",
    "carbonatedwater",
    "lrdserum",
    "morphine",
    "biochem",
    "opium",
    "painkillers",
    "heroin",
    "naloxone",
    "naltrexone",
    "ceftriaxone",
    "fentanyl",
    "ketchup",
    "milk",
    "chloroform",
    "highgradestimulant",
    "midgradestimulant",
    "lowgradestimulant",
    "applejuice",
    "orangejuice",
    "lemonade",
    "urine",
    "icetea",
    "soup",
    "chocolatemilk",
    "cereal",
    "coffee",
    "energydrink",
    "sportsdrink",
    "oliveoil",
    "hotsauce",
    "icecream",
    "yogurt",
    "mold",
    "powderedmilk",
    "radwater",
    "mercury",
    "soda",
    "alcohol",
    "bleach",
    "reliefcream",
    "localanesthetic",
    "woundglue",
    "braingrow",
    "mindwipe",
    "antidepressants",
    "antibiotics",
    "antivenom",
    "antiserum",
    "keratinbooster",
    "antirad",
    "sleepingpills",
    "procoagulant",
    "epinephrine",
    "oxyline",
    "sodiumnitroprusside",
    "vasopressin",
    "amiodarone",
    "streptokinase",
    "saline",
    "ringersolution",
    "blood",
    "redblood",
    "alienblood",
    "disinfectant",
    "groundwater",
    "lumalgae",
    "redsludge",
    "oil",
    "sap",
    "dirtywater",
    "fat",
    "soap",
    "producejuice",
    "refinedjuice",
]
_AVAILABLE_MODIFIERS = [
    {"index": 0, "name": "Foggy", "hide_on_first_layer": False},
    {"index": 1, "name": "Warm", "hide_on_first_layer": False},
    {"index": 2, "name": "Hot", "hide_on_first_layer": False},
    {"index": 3, "name": "Cold", "hide_on_first_layer": False},
    {"index": 4, "name": "Freezing", "hide_on_first_layer": False},
    {"index": 5, "name": "Flooded", "hide_on_first_layer": False},
    {"index": 6, "name": "Dry", "hide_on_first_layer": False},
    {"index": 7, "name": "Rainy", "hide_on_first_layer": True},
    {"index": 8, "name": "Infested", "hide_on_first_layer": False},
    {"index": 9, "name": "Ionized", "hide_on_first_layer": True},
    {"index": 10, "name": "Unchipped", "hide_on_first_layer": True},
    {"index": 11, "name": "Turbulent", "hide_on_first_layer": True},
    {"index": 12, "name": "Shiny", "hide_on_first_layer": False},
    {"index": 13, "name": "Oxygenated", "hide_on_first_layer": False},
    {"index": 14, "name": "Sterile", "hide_on_first_layer": False},
    {"index": 15, "name": "Stable", "hide_on_first_layer": False},
    {"index": 16, "name": "Beautiful", "hide_on_first_layer": False},
    {"index": 17, "name": "Unsightly", "hide_on_first_layer": True},
    {"index": 18, "name": "Rich", "hide_on_first_layer": False},
]


def _position(value):
    if hasattr(value, "position"):
        value = value.position
    if hasattr(value, "x") and hasattr(value, "y"):
        return float(value.x), float(value.y)
    return float(value[0]), float(value[1])


def _rotation(value):
    if value is None:
        return 0.0
    if isinstance(value, (int, float, np.integer, np.floating)):
        return float(value)
    if hasattr(value, "z"):
        return float(value.z)
    if hasattr(value, "rotation"):
        return float(value.rotation)
    return 0.0


def utils_create(
    env, assetpath, position_or_transform, rotation=0.0, *_args, nbt=None, **_kwargs
):
    if not isinstance(assetpath, str) or not assetpath:
        raise ValueError("entity asset path must be a non-empty string")
    if nbt is not None:
        if not isinstance(nbt, dict):
            raise TypeError("entity nbt must be a dictionary or None")
        nbt = dict(nbt)
    position = _position(position_or_transform)
    if assetpath.rsplit("/", 1)[-1].lower() in {
        "stalactite",
        "icestalactite",
        "turret",
    }:
        position = (position[0] - 1.0, position[1] - 1.0)
    flipped = False
    scale = getattr(position_or_transform, "scale", None)
    entity_scale = Vector3(
        getattr(scale, "x", 1.0),
        getattr(scale, "y", 1.0),
        getattr(scale, "z", 1.0),
    )
    if scale is not None:
        flipped = getattr(scale, "x", 1) < 0
    entity = _spawn_entity(
        env, assetpath, position, _rotation(rotation), flipped, entity_scale
    )
    if entity is None:
        return Plaything()
    if nbt is not None:
        entity.nbt = nbt
    if _is_crystal(assetpath):
        return _CrystalSpawnHandle(env, entity)
    return _EntityInstance(env, entity, _PrefabReference(assetpath, env=env))


def _is_crystal(assetpath):
    return assetpath.rsplit("/", 1)[-1].lower() in _CRYSTAL_ASSETS


def _in_entity_bounds(env, position):
    margin = 10
    return (
        -env.halfWidth - margin <= position[0] <= env.halfWidth + margin
        and -env.halfHeight - margin <= position[1] <= env.halfHeight + margin
    )


def _spawn_entity(
    env,
    assetpath,
    position,
    rotation=0.0,
    flipped=False,
    scale=Vector3.one,
    _ladder_length=None,
):
    if not isinstance(assetpath, str) or not assetpath:
        raise ValueError("entity asset path must be a non-empty string")
    if not _in_entity_bounds(env, position):
        return None
    store_nbt = getattr(env, "biomeDepth", None) == 7 and _is_crystal(assetpath)
    entity_scale = _component_value(scale)
    if len(entity_scale) == 2:
        entity_scale.append(1.0)
    entity = WorldEntity(
        assetpath,
        position,
        rotation,
        flipped,
        nbt={} if store_nbt else None,
        scale=tuple(entity_scale),
    )
    env.world_entities.append(entity)
    return entity


def _instantiate_entity(env, prefab, position, rotation=0.0):
    if not isinstance(prefab, _PrefabReference):
        raise TypeError("Instantiate requires a Resources.Load prefab reference")
    if position is None:
        raise TypeError("Instantiate requires a position")
    scale = prefab.localScale
    flipped = scale.x < 0
    entity = _spawn_entity(
        env,
        prefab.path,
        _position(position),
        _rotation(rotation),
        flipped,
    )
    if entity is None:
        return Plaything()
    entity.scale = tuple(_component_value(scale))
    if entity.nbt is not None:
        entity.nbt["scale"] = _component_value(scale)
    return _EntityInstance(env, entity, prefab)


def _roll_crystal_effects(env):
    if _next_random(env, xs_value) < 0.7:
        return []

    total_weight = sum(weight for _, weight in _CRYSTAL_EFFECTS)
    effects = []
    while True:
        selection = _next_random(env, xs_range_int, 0, total_weight)
        cumulative_weight = 0
        selected_effect = None
        for effect, weight in _CRYSTAL_EFFECTS:
            cumulative_weight += weight
            if selection < cumulative_weight:
                selected_effect = effect
                break
        if selected_effect is None:
            raise RuntimeError("crystal effect weight selection is out of range")
        if selected_effect in effects:
            break
        effects.append(selected_effect)
        if _next_random(env, xs_value) < 0.66:
            break
    return effects


class _CrystalSpawnHandle:
    __slots__ = ("_env", "_entity", "_finished")

    def __init__(self, env, entity):
        self._env = env
        self._entity = entity
        self._finished = False

    def GetComponent(self, _component):
        return self

    def GenerationFinished(self):
        if self._finished:
            return
        self._finished = True

        theta = math.radians(self._entity.rotation)
        up_x, up_y = -math.sin(theta), math.cos(theta)
        block_x = int(round(self._entity.position[0] + self._env.halfWidth - up_x * 2))
        block_y = int(round(self._entity.position[1] + self._env.halfHeight - up_y * 2))
        if not (0 <= block_x < self._env.width and 0 <= block_y < self._env.height):
            block = 0
        else:
            block = int(self._env.worldBlocks[block_x, block_y])
        if block == 0:
            self._env.world_entities.remove(self._entity)
            return

        flipped = _next_random(self._env, xs_value) > 0.5
        color_base = (
            (1.0, 0.0, 1.0, 1.0)
            if _next_random(self._env, xs_value) < 0.5
            else (0.0, 1.0, 1.0, 1.0)
        )
        color = [
            float(color_base[0] * _next_random(self._env, xs_range_float, 0.9, 1.0)),
            float(color_base[1] * _next_random(self._env, xs_range_float, 0.9, 1.0)),
            float(color_base[2] * _next_random(self._env, xs_range_float, 0.9, 1.0)),
            float(color_base[3]),
        ]
        light_intensity = float(_next_random(self._env, xs_range_float, 0.25, 1.0))
        self._entity.is_flipped = flipped
        crystal_asset = self._entity.assetpath.rsplit("/", 1)[-1].lower()
        spawn_offset = _CRYSTAL_ENTITY_SPAWNOFFSET[crystal_asset]
        self._entity.position = (
            self._entity.position[0] + up_x * spawn_offset,
            self._entity.position[1] + up_y * spawn_offset,
        )
        effects = _roll_crystal_effects(self._env)
        if self._entity.nbt is not None:
            self._entity.nbt.update(
                {
                    "scale": [-1.0 if flipped else 1.0, 1.0, 1.0],
                    "color": color,
                    "lightIntensity": light_intensity,
                    "effects": effects,
                }
            )


def _raycast_down(env, origin, distance):
    ox, oy = _position(origin)
    x = int(math.floor(ox + env.halfWidth))
    y = int(math.floor(oy + env.halfHeight))
    if not (0 <= x < env.width and 0 <= y < env.height):
        return None
    end_y = max(0, int(math.floor(y - max(0.0, distance))))
    for cell_y in range(y, end_y - 1, -1):
        block = int(env.worldBlocks[x, cell_y])
        if 1 <= block <= 42:
            return Plaything(Vector2(x - env.halfWidth, cell_y - env.halfHeight))
    return None


def _solid_cell(env, x, y):
    return (
        0 <= x < env.width
        and 0 <= y < env.height
        and 1 <= int(env.worldBlocks[x, y]) <= 42
    )


class _RaycastHit:
    __slots__ = ("point", "_hit")

    def __init__(self, point=None):
        self.point = Vector2.zero if point is None else point
        self._hit = point is not None

    def __bool__(self):
        return self._hit


def _ray_hit(origin, direction, distance):
    return _RaycastHit(
        Vector2(
            origin[0] + direction[0] * distance,
            origin[1] + direction[1] * distance,
        )
    )


def _raycast_axis_aligned(env, origin, direction, distance, grid_origin):
    grid_x, grid_y = grid_origin
    cell_x = int(math.floor(grid_x))
    cell_y = int(math.floor(grid_y))
    if direction[0] < 0 and grid_x == cell_x:
        cell_x -= 1
    if direction[1] < 0 and grid_y == cell_y:
        cell_y -= 1
    if _solid_cell(env, cell_x, cell_y):
        return _ray_hit(origin, direction, 0.0)

    if direction[0]:
        step = 1 if direction[0] > 0 else -1
        while True:
            boundary = cell_x + (1 if step > 0 else 0)
            hit_distance = (boundary - grid_x) / direction[0]
            if hit_distance > distance:
                return _RaycastHit()
            cell_x += step
            if _solid_cell(env, cell_x, cell_y):
                return _ray_hit(origin, direction, max(0.0, hit_distance))
    else:
        step = 1 if direction[1] > 0 else -1
        while True:
            boundary = cell_y + (1 if step > 0 else 0)
            hit_distance = (boundary - grid_y) / direction[1]
            if hit_distance > distance:
                return _RaycastHit()
            cell_y += step
            if _solid_cell(env, cell_x, cell_y):
                return _ray_hit(origin, direction, max(0.0, hit_distance))


def _raycast_dda(env, origin, direction, distance, grid_origin):
    grid_x, grid_y = grid_origin
    cell_x = int(math.floor(grid_x))
    cell_y = int(math.floor(grid_y))
    step_x = 1 if direction[0] > 0 else -1
    step_y = 1 if direction[1] > 0 else -1
    if direction[0] < 0 and grid_x == cell_x:
        cell_x -= 1
    if direction[1] < 0 and grid_y == cell_y:
        cell_y -= 1
    if _solid_cell(env, cell_x, cell_y):
        return _ray_hit(origin, direction, 0.0)

    delta_x = abs(1.0 / direction[0])
    delta_y = abs(1.0 / direction[1])
    boundary_x = cell_x + (1 if step_x > 0 else 0)
    boundary_y = cell_y + (1 if step_y > 0 else 0)
    max_x = (boundary_x - grid_x) / direction[0]
    max_y = (boundary_y - grid_y) / direction[1]

    while True:
        hit_distance = min(max_x, max_y)
        if hit_distance > distance:
            return _RaycastHit()
        if math.isclose(max_x, max_y, rel_tol=0.0, abs_tol=1e-12):
            next_x, next_y = cell_x + step_x, cell_y + step_y
            if _solid_cell(env, next_x, cell_y):
                return _ray_hit(origin, direction, hit_distance)
            if _solid_cell(env, cell_x, next_y):
                return _ray_hit(origin, direction, hit_distance)
            cell_x, cell_y = next_x, next_y
            max_x += delta_x
            max_y += delta_y
        elif max_x < max_y:
            cell_x += step_x
            max_x += delta_x
        else:
            cell_y += step_y
            max_y += delta_y
        if _solid_cell(env, cell_x, cell_y):
            return _ray_hit(origin, direction, hit_distance)


def _raycast_grid(env, origin, direction, distance):
    origin = _position(origin)
    direction = _position(direction)
    distance = float(distance)
    if distance <= 0:
        return _RaycastHit()

    direction_length = math.hypot(*direction)
    if direction_length == 0:
        return _RaycastHit()
    direction = (
        direction[0] / direction_length,
        direction[1] / direction_length,
    )
    grid_origin = (
        origin[0] + env.halfWidth,
        origin[1] + env.halfHeight,
    )
    if direction[0] == 0 or direction[1] == 0:
        return _raycast_axis_aligned(env, origin, direction, distance, grid_origin)
    return _raycast_dda(env, origin, direction, distance, grid_origin)


def _overlap_ground(env, position):
    x, y = _position(position)
    cell_x = int(math.floor(x + env.halfWidth))
    cell_y = int(math.floor(y + env.halfHeight))
    return _solid_cell(env, cell_x, cell_y)


class _Physics2D:
    def __init__(self, env, legacy_down=False):
        self._env = env
        self._legacy_down = legacy_down

    def Raycast(self, origin, direction, distance, layer_mask=None):
        if self._legacy_down:
            if direction.y >= 0 or direction.x != 0:
                raise NotImplementedError(
                    "generation currently supports downward raycasts"
                )
            return _raycast_down(self._env, origin, distance)
        return _raycast_grid(self._env, origin, direction, distance)

    def Linecast(self, start, end, layer_mask=None):
        start = Vector2(_position(start))
        end = Vector2(_position(end))
        direction = end - start
        return _raycast_grid(self._env, start, direction, direction.magnitude())

    def OverlapPoint(self, position, layer_mask=None):
        if _overlap_ground(self._env, position):
            return Plaything(Vector2(_position(position)))
        return Plaything()


def _draw_circle(env, pos, tile_id, radius, chance=1.0):
    if not 0 <= int(tile_id) <= 42:
        raise ValueError(f"solid tile ID out of range: {tile_id}")
    cx, cy = int(pos.x), int(pos.y)
    radius = max(0, int(radius))
    for x in range(max(0, cx - radius), min(env.width, cx + radius + 1)):
        for y in range(max(0, cy - radius), min(env.height, cy + radius + 1)):
            if (x - cx) ** 2 + (y - cy) ** 2 <= radius**2:
                if chance >= 1 or _next_random(env, xs_value) < chance:
                    env.worldBlocks[x, y] = tile_id


def _generate_block_circle(
    env,
    pos,
    size,
    block,
    chance,
    chance_end,
    auto_update_chunk=False,
    force=False,
    ignore_infinirock=False,
):
    size = int(size)
    if not 0 <= int(block) <= 42:
        raise ValueError(f"solid tile ID out of range: {block}")
    for i in range(size * 2):
        for j in range(size * 2):
            distance = Vector2.Distance(
                pos + Vector2.up * j + Vector2.right * i - Vector2.one * size,
                pos,
            )
            if distance >= size:
                continue
            threshold = Mathf.Lerp(chance, chance_end, distance / size)
            if _next_random(env, xs_range_float, 0.0, 1.0) >= threshold:
                continue
            block_pos = env.WorldToBlockPos(pos)
            x = min(env.width - 1, max(0, int(block_pos.x - size + i)))
            y = min(env.height - 1, max(0, int(block_pos.y - size + j)))
            current = int(env.worldBlocks[x, y])
            if not (
                (current > 0 and (not ignore_infinirock or current != 14)) or force
            ):
                continue
            env.worldBlocks[x, y] = block


class _PrefabReference:
    def __init__(self, path, child_index=None, env=None):
        self.path = path
        self.child_index = child_index
        self._env = env

    @property
    def transform(self):
        return self

    def GetChild(self, index):
        return _PrefabReference(self.path, int(index), self._env)

    def GetComponent(self, _component):
        return self

    def _entity_data(self):
        if self._env is None:
            return {}
        template = self._env._package.get("structures", {}).get(self.path, {})
        entities = template.get("entities", ())
        if self.child_index is not None:
            selected = [
                entity
                for entity in entities
                if entity.get("parent_child_index") == self.child_index
            ]
            if selected:
                return selected[0]
        return next(
            (entity for entity in entities if entity.get("is_direct_child", False)),
            next(iter(entities), {}),
        )

    @property
    def eulerAngles(self):
        return Vector3(0.0, 0.0, float(self._entity_data().get("rotation_deg", 0.0)))

    @property
    def localScale(self):
        scale = self._entity_data().get("scale", {})
        return Vector3(
            float(scale.get("x", 1.0)),
            float(scale.get("y", 1.0)),
            float(scale.get("z", 1.0)),
        )

    @property
    def has_building_entity(self):
        return bool(self._entity_data())


class _Resources:
    def __init__(self, env):
        self._env = env

    def Load(self, *args):
        path = args[-1]
        if not isinstance(path, str):
            raise TypeError("resource path must be a string")
        return _PrefabReference(path, env=self._env)


class _ComponentType:
    __slots__ = ("name",)

    def __init__(self, name):
        self.name = name


class _ComponentCallback:
    __slots__ = ("_component", "_name")

    def __init__(self, component, name):
        self._component = component
        self._name = name

    def __call__(self, *_args, **_kwargs):
        return None


class _EntityComponent:
    __slots__ = ("_entity", "_name", "_values")

    def __init__(self, entity, name):
        object.__setattr__(self, "_entity", entity)
        object.__setattr__(self, "_name", name)
        object.__setattr__(self, "_values", {})

    def _component_data(self):
        if self._entity.nbt is None:
            return None
        return self._entity.nbt.setdefault("components", {}).setdefault(self._name, {})

    def __getattr__(self, name):
        if name == "points":
            if self._entity.nbt is None:
                return self._values.setdefault(name, [])
            return self._values.setdefault(
                name, self._component_data().setdefault(name, [])
            )
        if name in self._values:
            return self._values[name]
        data = self._component_data()
        if data is not None and name in data:
            return data[name]
        return _ComponentCallback(self, name)

    def __setattr__(self, name, value):
        if name.startswith("_"):
            object.__setattr__(self, name, value)
            return
        self._values[name] = value
        if self._name == "SpriteRenderer" and name == "size":
            if self._entity.nbt is None:
                self._entity.nbt = {}
        data = self._component_data()
        if name != "points" and data is not None:
            data[name] = _component_value(value)


def _component_value(value):
    if hasattr(value, "x") and hasattr(value, "y"):
        coordinates = [float(value.x), float(value.y)]
        if hasattr(value, "z"):
            coordinates.append(float(value.z if value.z is not None else 1.0))
        return coordinates
    if isinstance(value, (tuple, list)):
        return [_component_value(component) for component in value]
    return value


class _EntityTransform:
    __slots__ = ("_entity",)

    def __init__(self, entity):
        self._entity = entity

    @property
    def position(self):
        return Vector2(self._entity.position)

    @position.setter
    def position(self, value):
        self._entity.position = _position(value)

    @property
    def eulerAngles(self):
        return Vector3(0.0, 0.0, self._entity.rotation)

    @property
    def localScale(self):
        return Vector3(*self._entity.scale)

    @localScale.setter
    def localScale(self, value):
        scale = _component_value(value)
        if len(scale) == 2:
            scale.append(1.0)
        self._entity.is_flipped = scale[0] < 0
        self._entity.scale = tuple(scale)
        if self._entity.nbt is not None:
            self._entity.nbt["scale"] = scale

    def GetChild(self, _index):
        return self


class _EntityInstance:
    __slots__ = ("_env", "_entity", "_prefab", "transform")

    def __init__(self, env, entity, prefab):
        self._env = env
        self._entity = entity
        self._prefab = prefab
        self.transform = _EntityTransform(entity)

    def GetComponent(self, component):
        name = getattr(
            component, "name", getattr(component, "__name__", str(component))
        )
        if name == "BuildingEntity" and not self._prefab.has_building_entity:
            return Plaything()
        return _EntityComponent(self._entity, name)


class _BodyProxy:
    def __init__(self, env):
        self._env = env

    @property
    def transform(self):
        return self

    @property
    def position(self):
        return self._env.bodypos


class _Quaternion:
    identity = 0.0

    @staticmethod
    def Euler(*angles):
        if len(angles) == 1:
            return _rotation(angles[0])
        if len(angles) != 3:
            raise TypeError("Quaternion.Euler expects a Vector3 or three angles")
        return float(angles[2])


class _Color:
    gray = (0.5, 0.5, 0.5, 1.0)
    white = (1.0, 1.0, 1.0, 1.0)

    @staticmethod
    def Lerp(first, second, amount):
        return tuple(float(a + (b - a) * amount) for a, b in zip(first, second))


class _UnityObject:
    def __init__(self, env):
        self._env = env

    def Instantiate(self, *args, **kwargs):
        prefab = kwargs.pop("original", None)
        if prefab is None:
            prefab = next(
                (arg for arg in args if isinstance(arg, _PrefabReference)), None
            )
        if prefab is None:
            raise TypeError("Instantiate requires a packaged prefab reference")

        position = kwargs.pop("position", None)
        if position is None:
            position = next(
                (
                    arg
                    for arg in args
                    if arg is not prefab
                    and not isinstance(arg, (int, float))
                    and not isinstance(arg, _PrefabReference)
                ),
                None,
            )
        rotation = kwargs.pop("rotation", None)
        if rotation is None:
            rotation = next(
                (
                    arg
                    for arg in args
                    if arg is not prefab
                    and arg is not position
                    and isinstance(arg, (int, float))
                ),
                0.0,
            )
        return _instantiate_entity(self._env, prefab, position, rotation)


class _FluidGrid:
    def __init__(self, env):
        self._env = env

    @staticmethod
    def _coordinates(index):
        if isinstance(index, tuple) and len(index) == 2:
            return int(index[0]), int(index[1])
        if hasattr(index, "x") and hasattr(index, "y"):
            return int(index.x), int(index.y)
        raise TypeError("fluid grid indices must be an (x, y) pair")

    def __getitem__(self, index):
        x, y = self._coordinates(index)
        value = int(self._env.worldBlocks[x, y])
        return value - 42 if value >= 43 else 0

    def __setitem__(self, index, value):
        x, y = self._coordinates(index)
        value = int(value)
        current = int(self._env.worldBlocks[x, y])
        if value == 0:
            if current >= 43:
                self._env.worldBlocks[x, y] = 0
        elif 1 <= value <= 213:
            if current == 0:
                self._env.worldBlocks[x, y] = value + 42
        else:
            raise ValueError(f"legacy liquid ID must be between 0 and 213, got {value}")


class _FluidManager:
    def __init__(self, env):
        self.fluid = _FluidGrid(env)

    def StartFill(self, block_pos, liquid_type, max_fill):
        from tools.liqfiller import start_fill

        liquid_id = int(liquid_type) + 42
        if not 43 <= liquid_id <= 255:
            raise ValueError(f"unsupported game liquid type: {liquid_type}")
        return start_fill(self._env, block_pos, liquid_id, max_fill)

    def GetLiquid(self, block_pos):
        return self.fluid[block_pos]

    def SetLiquid(self, block_pos, liquid_type):
        self.fluid[block_pos] = liquid_type


def _next_random(env, random_fn, *args):
    env.xs_state[:], value = random_fn(env.xs_state, *args)
    return value


class Environment:
    def __init__(self, world_state, package=None, season="", force_modifier=None):
        from gpu_fnl import pyglslfnl

        self._state = world_state
        self._consolelog = world_state._consolelog
        self._package = package or {}
        self.season = season
        modifier_names = {modifier["name"] for modifier in _AVAILABLE_MODIFIERS}
        if force_modifier is not None and force_modifier not in modifier_names:
            raise ValueError(f"Unknown forced modifier: {force_modifier!r}")
        self.force_modifier = force_modifier
        self.biomeDepth = world_state.biome_depth
        self.width = world_state.width
        self.height = world_state.height
        self.chunkWidth = world_state.chunk_width
        self.chunkHeight = world_state.chunk_height
        self.CHUNKSIZE = 64
        self.HALFCHUNKSIZE = 32
        self.halfWidth = world_state.half_width
        self.halfHeight = world_state.half_height
        self.worldBlocks = world_state.world_blocks
        self.world_entities = world_state.world_entities
        self.worldBuildingEntities = self.world_entities
        self.bodypos = Vector2.zero
        self.body = _BodyProxy(self)
        self._packaged_world_place_entities = None
        self.PlayerCamera = SimpleNamespace(main=SimpleNamespace(body=self.body))
        self.fluid = world_state.world_blocks
        self.xs_state = world_state.random_state
        self.xs_value = xs_value
        self.xs_range_ambig = xs_range_ambig
        self.xs_range_float = xs_range_float
        self.xs_range_int = xs_range_int
        self.Random = RandomShim(
            self.xs_state, xs_range_ambig, xs_range_float, xs_range_int
        )
        self.UnityEngine = make_unity_engine(self.Random)
        self.UnityEngine.Object = _UnityObject(self)
        self.UnityEngine.Quaternion = _Quaternion
        self.UnityEngine.Color = _Color
        self.Vector2 = self.Vector2Int = Vector2
        self.Vector3 = self.Vector3Int = Vector3
        self.Quaternion = _Quaternion
        self.Color = _Color
        self.Math = Math
        self.Mathf = Mathf
        self.MathF = Math
        self.math = math
        self.np = np
        self.random_choice = random.choice
        self.FastNoiseLite = FastNoiseLite
        self.pyglslfnl = pyglslfnl
        self._yield_control_await = None
        self.WorldGeneration = world_state.run_settings
        self.totalLootRarity = None
        self.GetRunSettingFloat = world_state.run_settings.GetRunSettingFloat
        self.biomeOverride = None
        self.fillnet = self.fillstart = self.fillorder = self.groundy = None
        self.Physics2D = _Physics2D(self, legacy_down=True)
        self.EntityPhysics2D = _Physics2D(self)
        self.LayerMask = Plaything()
        self.fluid_manager = _FluidManager(self)
        self.fluid_manager._env = self
        self.FluidManager = SimpleNamespace(main=self.fluid_manager)
        self.AudioSource = _ComponentType("AudioSource")
        self.BuildingEntity = _ComponentType("BuildingEntity")
        self.Climbable = _ComponentType("Climbable")
        self.Item = _ComponentType("Item")
        self.SpriteRenderer = _ComponentType("SpriteRenderer")
        self.StalactiteDropper = _ComponentType("StalactiteDropper")
        self.CrystalBehaviour = Plaything()
        self.Resources = _Resources(self)
        self.GameObject = _ComponentType("GameObject")
        self.Tilemap = Plaything()
        self.utils_create = lambda *args, **kwargs: utils_create(self, *args, **kwargs)
        self.UpdateWorld = lambda: self._consolelog("UpdateWorld called...")
        self.GenerateBlockCircle = lambda *args, **kwargs: _generate_block_circle(
            self, *args, **kwargs
        )
        self.SimpleBlockCircle = lambda pos, radius, tile_id: _draw_circle(
            self, pos, tile_id, radius
        )
        self.DrawLine = self._draw_line
        self.DrawEmptyLine = lambda a, b, thickness: self._draw_line(a, b, thickness, 0)
        self.WorldToBlockPos = lambda pos: Vector2(
            int(pos.x + self.halfWidth), int(pos.y + self.halfHeight)
        )
        self.BlockToWorldPos = lambda pos: Vector2(
            pos.x - self.halfWidth - 0.5, pos.y - self.halfHeight - 0.5
        )
        self.try_generate_specific = lambda *args, **kwargs: try_generate_specific(
            self, *args, **kwargs
        )
        self.SetBlockNoUpdate = self._set_block
        self.SetBlock = self._set_block
        self.GenerateOres = None  # filled in runtime
        self.GenerateObjectAtPos = self._generate_object_at_pos
        self.GenerateEntityAtPos = self._generate_entity_at_pos
        self.GenerateCollapsedPods = self._generate_collapsed_pods
        self.GenerateLifePods = self._generate_life_pods
        self.SetLoadingText = self._consolelog
        self.PlaceLiquids = self._place_liquids
        self.WorldGenerateWorldBorders = self._generate_world_borders
        self.GetBlock = self._get_block
        self.isSoil = self._is_soil
        self.GetClosestChunk = self._get_closest_chunk

        self.isMercRun = world_state.force_merc_run
        self.layerModifier = None
        self.ItemLock = Plaything()
        self.WorldPlaceChip = self._world_place_chip
        self.WorldPlacePlayer = self._world_place_player

        self.as_dict = {
            key: value for key, value in vars(self).items() if not key.startswith("_")
        }
        self.as_dict.update(
            {
                "worldBuildingEntities": self.world_entities,
                "worldBlocks": self.worldBlocks,
                "worldEntities": self.world_entities,
                "DistributeEntities": self.DistributeEntities,
                "WorldPlaceEntities": self.WorldPlaceEntities,
            }
        )

    def DistributeEntities(
        self,
        bas_obj,
        min_per_chunk,
        max_per_chunk,
        spawn_y_offset=0.0,
        random_rotation=0.0,
        spawn_y_offset_deviation=0.0,
        spawn_in_ground=False,
        random_flip=False,
        check_func=None,
        is_trap=False,
        direction=Vector2.zero,
        force_flip=False,
    ):
        if direction == Vector2.zero:
            direction = Vector2.down

        count = (
            self.chunkWidth
            * self.chunkHeight
            * _next_random(self, xs_range_float, min_per_chunk, max_per_chunk)
        )
        for _ in range(math.ceil(max(0.0, count))):
            x = _next_random(
                self, xs_range_ambig, 0 - int(self.halfWidth), self.halfWidth
            )
            maximum_y = self.bodypos.y - 5.0 if is_trap else self.halfHeight
            y = _next_random(self, xs_range_ambig, 0 - int(self.halfHeight), maximum_y)
            position = Vector2(x, y)
            if _overlap_ground(self, position) and not spawn_in_ground:
                continue

            hit = _raycast_grid(self, position, direction, self.CHUNKSIZE)
            if not hit:
                continue
            point = hit.point
            if not (
                abs(point.x) < self.halfWidth - 1.0
                and abs(point.y) < self.halfHeight - 1.0
            ):
                continue
            block_position = self.WorldToBlockPos(point - Vector2.up * 0.5)
            if check_func is not None and not check_func(block_position):
                continue

            spawn_offset = _next_random(
                self,
                xs_range_float,
                spawn_y_offset - spawn_y_offset_deviation,
                spawn_y_offset + spawn_y_offset_deviation,
            )
            base_rotation = _rotation(bas_obj.transform.eulerAngles)
            rotation_offset = _next_random(
                self, xs_range_float, 0.0 - random_rotation, random_rotation
            )
            instance = _instantiate_entity(
                self,
                bas_obj,
                point - direction * spawn_offset,
                base_rotation + rotation_offset,
            )
            if not instance:
                continue

            building_entity = instance.GetComponent(self.BuildingEntity)
            if building_entity:
                building_entity.blockPlacedOn = self.WorldToBlockPos(
                    point + direction * 0.5
                )

            instance.transform.position -= Vector2.one

            if random_flip:
                instance.transform.localScale = Vector3(
                    -1.0 if _next_random(self, xs_range_float, 0.0, 1.0) > 0.5 else 1.0,
                    1.0,
                    1.0,
                )
            if force_flip:
                instance.transform.localScale = Vector3(-1.0, 1.0, 1.0)

    async def WorldPlaceEntities(self):
        if self._packaged_world_place_entities is None:
            raise RuntimeError("packaged WorldPlaceEntities is not initialized")
        result = await self._packaged_world_place_entities()
        self.as_dict["xs_state"] = tuple(self.xs_state)
        return result

    async def FinishWorldGeneration(self):
        self._distribute_mini_barrels()
        modifier = self._apply_layer_modifiers()
        self.as_dict["xs_state"] = tuple(self.xs_state)
        self._consolelog(f"rolled modifier {modifier}")
        return modifier

    def _draw_line(self, a, b, thickness, tile_id):
        x0, y0 = int(a.x), int(a.y)
        x1, y1 = int(b.x), int(b.y)
        steps = max(abs(x1 - x0), abs(y1 - y0), 1)
        radius = max(0, int(thickness) // 2)
        for step in range(steps + 1):
            x = round(x0 + (x1 - x0) * step / steps)
            y = round(y0 + (y1 - y0) * step / steps)
            _draw_circle(self, Vector2(x, y), tile_id, radius)

    def _set_block(self, pos, block):
        x = int(Mathf.Clamp(pos.x, 0, self.width - 2))
        y = int(Mathf.Clamp(pos.y, 0, self.height - 2))
        block = int(block)
        if not 0 <= block <= 42:
            raise ValueError(f"solid tile ID out of range: {block}")
        self.worldBlocks[x, y] = block

    def _get_block(self, pos):
        x = int(Mathf.Clamp(pos.x, 0, self.width - 1))
        y = int(Mathf.Clamp(pos.y, 0, self.height - 1))
        return int(self.worldBlocks[x, y])

    def _is_soil(self, pos):
        block = self._get_block(pos)
        return block in (2, 15, 16, 23) or 30 < block < 34

    def _get_closest_chunk(self, _pos):
        return SimpleNamespace(transform=Plaything())

    def _generate_object_at_pos(
        self, pos, prefab, chance=1.0, gen_mode=False, *args, **kwargs
    ):
        path = prefab.path if isinstance(prefab, _PrefabReference) else prefab
        template = self._package.get("structures", {}).get(path)
        if template is None:
            raise KeyError(f"structure prefab {path!r} is not packaged")
        child_index = (
            prefab.child_index if isinstance(prefab, _PrefabReference) else None
        )
        _place_template(
            self, template, pos, chance=float(chance), child_index=child_index
        )
        return True

    def _generate_entity_at_pos(self, pos, prefab, *args, **kwargs):
        path = prefab.path if isinstance(prefab, _PrefabReference) else prefab
        template = self._package.get("structures", {}).get(path)
        if template is None:
            raise KeyError(f"structure prefab {path!r} is not packaged")
        _place_entities(self, template, pos - Vector2.one * 0.5)

    def _generate_collapsed_pods(self, amount):
        count = math.ceil(
            self.chunkWidth * self.chunkHeight * amount * self.totalLootRarity
        )
        for _ in range(count):
            position = self._random_pod_position()
            block_pos = self.WorldToBlockPos(position)
            self._erode_pod_terrain(block_pos)
            self.GenerateObjectAtPos(
                block_pos,
                self.Resources.Load("LifepodCollapsed")
                .transform.GetChild(0)
                .GetComponent(self.Tilemap),
                0.88,
                True,
            )
            if _next_random(self, xs_value) < 0.9:
                magazines = ("magazinebase", "riflemagazine", "smallmagazine")
                magazine = magazines[
                    _next_random(self, xs_range_int, 0, len(magazines))
                ]
                self.utils_create(
                    magazine,
                    position,
                    _next_random(self, xs_range_float, 0.0, 360.0),
                )
                _next_random(self, xs_value)
            for _ in range(3):
                if _next_random(self, xs_range_float, 0.0, 1.0) < 0.3:
                    self.utils_create(
                        "experimentflesh",
                        position
                        + Vector2.right * _next_random(self, xs_range_float, -3.0, 3.0),
                    )
            if _next_random(self, xs_range_float, 0.0, 1.0) < 0.8:
                self.utils_create(
                    "internalorgans",
                    position
                    + Vector2.right * _next_random(self, xs_range_float, -3.0, 3.0),
                )

            self._yield_control_await()

    def _generate_life_pods(self, amount):
        count = math.ceil(
            self.chunkWidth * self.chunkHeight * amount * self.totalLootRarity
        )
        for _ in range(count):
            position = self._random_pod_position()
            block_pos = self.WorldToBlockPos(position)
            self._erode_pod_terrain(block_pos)
            prefab = self.Resources.Load("Lifepod")
            self.GenerateObjectAtPos(
                block_pos,
                prefab.transform.GetChild(0).GetComponent(self.Tilemap),
                0.95,
                True,
            )
            self.GenerateEntityAtPos(self.BlockToWorldPos(block_pos), prefab)

            if (
                _next_random(self, xs_value)
                < self.GetRunSettingFloat("traderchance") * 0.01
            ):
                offset = _next_random(self, xs_range_int, -4, 4)
                trader_id = _next_random(self, xs_range_int, 1, 4)
                self.utils_create(
                    f"trader{trader_id}",
                    self.BlockToWorldPos(block_pos + Vector2(offset, -7))
                    - Vector2.one * 0.5,
                )
            else:
                self.utils_create(
                    "lifepodchest",
                    self.BlockToWorldPos(block_pos + Vector2(0, -6))
                    - Vector2.one * 0.5,
                )

            for _ in range(3):
                if _next_random(self, xs_range_float, 0.0, 1.0) < 0.05:
                    self.utils_create(
                        "experimentflesh",
                        position
                        + Vector2.right * _next_random(self, xs_range_float, -3.0, 3.0),
                    )
            if _next_random(self, xs_range_float, 0.0, 1.0) < 0.05:
                self.utils_create(
                    "internalorgans",
                    position
                    + Vector2.right * _next_random(self, xs_range_float, -3.0, 3.0),
                )
            if _next_random(self, xs_range_float, 0.0, 1.0) < 0.5:
                self.utils_create(
                    "LoreNote",
                    position
                    + Vector2.right * _next_random(self, xs_range_float, -3.0, 3.0)
                    + Vector2.up * _next_random(self, xs_range_float, -6.0, -1.0),
                )
            if _next_random(self, xs_range_float, 0.0, 1.0) < 0.285:
                self.utils_create(
                    "epda",
                    position,
                    _next_random(self, xs_range_float, 0.0, 360.0),
                )
            if _next_random(self, xs_value) < 0.2:
                defibrack_pos = position + Vector2.right * _next_random(
                    self, xs_range_float, -1.5, 1.5
                )
                self.utils_create("Special/defibrack", defibrack_pos)
                _next_random(self, xs_value)
                _next_random(self, xs_value)
                if _next_random(self, xs_value) < 0.75:
                    device = "manualdefibrillator"
                else:
                    device = "aed"
                self.utils_create(device, defibrack_pos)
            self._yield_control_await()

    def _random_pod_position(self):
        half = int(self.halfWidth)
        x = _next_random(self, xs_range_int, -half + 32, half - 32)
        y = _next_random(self, xs_range_int, -half + 32, half - 32)
        position = Vector2(x, y)
        hit = _raycast_down(self, position, 400)
        return hit.point if hit else position

    def _erode_pod_terrain(self, block_pos):
        center = 45
        for dx in range(90):
            for dy in range(90):
                distance = math.hypot(dx - center, dy - center)
                upper = 12.0 / (distance * 0.8) if distance else 1e9
                radius = 45.0 * _next_random(self, xs_range_float, 0.0, upper)
                if distance >= radius:
                    continue
                if _next_random(self, xs_range_float, 0.0, 1.0) >= 0.7:
                    continue
                x = min(self.width - 1, max(0, int(block_pos.x) - center + dx))
                y = min(self.height - 1, max(0, int(block_pos.y) - center + dy + 2))
                if int(self.worldBlocks[x, y]) > 0:
                    self.worldBlocks[x, y] = _next_random(self, xs_range_int, 0, 5)

    def _place_liquids(self, per_chunk, legacy_type, max_fill):
        from tools.liqfiller import place_liquids

        liquid_id = int(legacy_type) + 42
        if not 43 <= liquid_id <= 255:
            raise ValueError(f"unsupported game liquid type: {legacy_type}")
        return place_liquids(self, per_chunk, liquid_id, max_fill)

    def _generate_world_borders(self):
        self.SetLoadingText("gengeneratingborders")
        num = 0.125
        for i in range(8):
            for j in range(self.height):
                if _next_random(self, xs_range_float, 0.0, 1.0) > i * num:
                    self.worldBlocks[i, j] = 14
        for k in range(8):
            for l in range(self.height):
                if _next_random(self, xs_range_float, 0.0, 1.0) > k * num:
                    self.worldBlocks[self.width - 1 - k, l] = 14

    def _world_place_chip(self):
        if not (self.isMercRun or not _next_random(self, xs_value) > 0.25):
            return
        chip_asset = _CHIP_BY_DEPTH.get(self.biomeDepth)
        if chip_asset is None:
            return

        vector = Vector2(
            _next_random(
                self,
                xs_range_ambig,
                (0 - int(self.halfHeight)) * 0.66,
                self.halfWidth * 0.66,
            ),
            _next_random(
                self,
                xs_range_ambig,
                (0 - int(self.halfHeight)) * 0.66,
                self.halfHeight * 0.66,
            ),
        )
        pos = self.WorldToBlockPos(vector)
        self.GenerateObjectAtPos(
            pos,
            self.Resources.Load(self.GameObject, "Structures/ChipSite").GetComponent(
                self.Tilemap
            ),
            0.75,
            True,
        )
        self.utils_create(chip_asset, vector, 0.0)

    def _place_body(self):
        _on_placed = lambda: self.utils_create(
            "jimmy",
            self.bodypos - Vector2(0, 3),
            0.0,
        )
        x = self.width // 2

        if self.biomeDepth == 10:
            for block_y in range(self.height):
                block = int(self.worldBlocks[x, block_y])
                if 1 <= block <= 42:
                    continue
                self.bodypos = Vector2(0, block_y - self.halfHeight)
                _on_placed()
                return
        else:
            found_air = False
            for block_y in range(self.height - 1, -1, -1):
                solid = 1 <= int(self.worldBlocks[x, block_y]) <= 42
                if not solid:
                    found_air = True
                elif found_air:
                    self.bodypos = Vector2(0, block_y - self.halfHeight)
                    _on_placed()
                    return

        raise RuntimeError("No valid player spawnpoint!")

    def _world_place_player(self):
        self.SetLoadingText("genplacingplayer")
        self._place_body()

        if self.biomeDepth == 0:
            self.GenerateBlockCircle(self.bodypos, 30, 3, 0.8, 0.0, True)
            self.GenerateBlockCircle(self.bodypos, 36, 4, 0.3, 0.0, True)
            self.GenerateBlockCircle(self.bodypos, 30, 0, 0.15, 0.0, True)
            start_pos = self.WorldToBlockPos(self.bodypos + Vector2.up * 4)
            start_prefab = self.Resources.Load("LifepodStart")
            self.GenerateObjectAtPos(
                start_pos,
                start_prefab.transform.GetChild(0).GetComponent(self.Tilemap),
                0.97,
            )
            lifepod_prefab = self.Resources.Load("Lifepod")
            self.GenerateEntityAtPos(self.BlockToWorldPos(start_pos), lifepod_prefab)

            if self.season == "holidays":
                self.utils_create(
                    "present",
                    self.bodypos + Vector2.right * self.Random.Range(-2.0, 2.0),
                    0.0,
                )
                self.utils_create("Special/holidaytree", self.bodypos, 0.0)
            elif self.season == "halloween":
                self.utils_create(
                    "candybar",
                    self.bodypos + Vector2.right * self.Random.Range(-2.0, 2.0),
                    0.0,
                )
                self.utils_create(
                    "hardcandy",
                    self.bodypos + Vector2.right * self.Random.Range(-2.0, 2.0),
                    0.0,
                )
                self.utils_create(
                    "Special/jackolantern",
                    self.bodypos + Vector2.down * 1.5,
                    0.0,
                )

        block_pos = self.WorldToBlockPos(self.bodypos)
        for x in range(
            max(0, int(block_pos.x) - 16),
            min(self.width, int(block_pos.x) + 17),
        ):
            for y in range(
                max(1, int(block_pos.y) - 16),
                min(self.height - 1, int(block_pos.y) + 17),
            ):
                self.FluidManager.main.SetLiquid(Vector2(x, y), 0)
        return self.bodypos

    def _distribute_mini_barrels(self):
        num = (
            self.chunkWidth
            * self.chunkHeight
            * _next_random(self, xs_range_float, 0.18, 0.2)
            * self.totalLootRarity
            * (1.75 if self.biomeDepth == 8 else 1.0)
        )
        i = 0
        while i < num:
            vector = Vector2(
                _next_random(self, xs_range_float, -self.halfWidth, self.halfWidth),
                _next_random(
                    self, xs_range_float, -self.halfHeight, self.bodypos.y - 5.0
                ),
            )
            if _overlap_ground(self, vector):
                i += 1
                continue

            raycastHit2D = _raycast_down(self, vector, self.CHUNKSIZE)
            if raycastHit2D:
                num2 = max(
                    1,
                    round(
                        _next_random(self, xs_value)
                        * _next_random(self, xs_value)
                        * 8.0
                    ),
                )
                liquids = [
                    (
                        _LIQUID_REGISTRY[
                            _next_random(self, xs_range_int, 0, len(_LIQUID_REGISTRY))
                        ],
                        float(
                            _next_random(self, xs_value)
                            * 10000.0
                            / num2
                            * _next_random(self, xs_value)
                        ),
                    )
                    for _ in range(num2)
                ]
                self.utils_create(
                    "minibarrel",
                    raycastHit2D.point + Vector2.up,
                    nbt={"liquids": liquids},
                )
            i += 1

    def _apply_layer_modifiers(self):
        self.layerModifier = None
        if self.force_modifier is not None:
            modifier_name = self.force_modifier
        else:
            chance = self.GetRunSettingFloat("layermodifierchance")
            if _next_random(self, xs_value) >= chance * 0.01:
                return None

            if self.biomeDepth <= 1 or self.biomeDepth == 10:
                pool = [m for m in _AVAILABLE_MODIFIERS if not m["hide_on_first_layer"]]
            elif self.isMercRun:
                pool = [m for m in _AVAILABLE_MODIFIERS if m["name"] != "Unchipped"]
            else:
                pool = _AVAILABLE_MODIFIERS

            chosen = pool[_next_random(self, xs_range_int, 0, len(pool))]
            modifier_name = chosen["name"]

        match modifier_name:
            case "Flooded":
                if self.biomeDepth != 8:
                    self.PlaceLiquids(25, 1, 600)
            case "Dry":
                self.worldBlocks[self.worldBlocks >= 43] = 0
            case "Infested":
                self.DistributeEntities(
                    self.Resources.Load("shadecrawler"), 1.7, 1.8, 2, 180, is_trap=True
                )
            case "Ionized":
                self.DistributeEntities(
                    self.Resources.Load("radbarrel"),
                    1.2,
                    1.3,
                    1.5,
                    0,
                    0,
                    False,
                    False,
                    None,
                    True,
                    Vector2.zero,
                    False,
                )
                self.DistributeEntities(
                    self.Resources.Load("antirad"),
                    0.25,
                    0.3,
                    1,
                    0,
                    0,
                    False,
                    False,
                    None,
                    True,
                    Vector2.zero,
                    False,
                )
            case "Rich":
                self.GenerateOres(True)
                self.GenerateOres(True)

        self.layerModifier = modifier_name
        return modifier_name


def try_generate_specific(
    env,
    attempts,
    resource_path,
    block_chance,
    gen_mode,
    *,
    ground=False,
    entity=False,
    child_index=None,
    circles=(),
):
    template = env._package.get("structures", {}).get(resource_path)
    count = math.ceil(max(0, attempts))
    placed = 0
    for _ in range(count):
        x = _next_random(env, xs_range_int, 0, env.width)
        y = _next_random(env, xs_range_int, 0, env.height)
        position = Vector2(x, y)
        if ground:
            hit = _raycast_down(
                env, Vector2(x - env.halfWidth, y - env.halfHeight), env.height
            )
            if hit is None:
                continue
            position = env.WorldToBlockPos(hit.point)
        for circle in circles:
            env.GenerateBlockCircle(
                env.BlockToWorldPos(position),
                *circle,
            )
        if template is not None:
            _place_template(
                env,
                template,
                position,
                float(block_chance),
                child_index=child_index,
            )
            if entity:
                _place_entities(
                    env, template, env.BlockToWorldPos(position) - Vector2.one * 0.5
                )
        else:
            raise KeyError(f"structure prefab {resource_path!r} is not packaged")
        placed += 1
    env._yield_control_await()
    return placed


def _place_template(env, template, origin, chance=1.0, child_index=None):
    # env._consolelog(template)
    tilemaps = template.get("tilemaps", ())
    if child_index is not None:
        selected = [
            tilemap for tilemap in tilemaps if tilemap.get("child_index") == child_index
        ]
        if not selected and 0 <= child_index < len(tilemaps):
            selected = [tilemaps[child_index]]
        tilemaps = selected
    else:
        roots = [tilemap for tilemap in tilemaps if tilemap.get("is_root")]
        if roots:
            tilemaps = roots

    for tilemap in tilemaps:
        for x, y, tile_id in tilemap.get("tiles", ()):
            if _next_random(env, xs_range_float, 0.0, 1.0) >= chance:
                continue
            tile_id = int(tile_id)
            if not 0 <= tile_id <= 42:
                raise ValueError(f"structure solid tile ID out of range: {tile_id}")
            tilemap_origin = tilemap.get("origin", {})
            target_x = int(origin.x) + int(tilemap_origin.get("x", 0)) + int(x)
            target_y = int(origin.y) + int(tilemap_origin.get("y", 0)) + int(y)
            if 0 <= target_x < env.width and 0 <= target_y < env.height:
                env.worldBlocks[target_x, target_y] = tile_id


def _place_entities(env, template, world_origin):
    for entry in template.get("entities", ()):
        if not entry.get("is_direct_child", True):
            continue
        pos = entry["position"]
        assetpath = entry.get("assetpath") or entry.get("id") or entry.get("name")
        scale = entry.get("scale", {})
        entity = _spawn_entity(
            env,
            assetpath,
            (world_origin.x + float(pos["x"]), world_origin.y + float(pos["y"])),
            float(entry.get("rotation_deg", 0.0)),
            float(scale.get("x", 1.0)) < 0,
        )
        length = entry.get("length")
        if entity is not None and length is not None and float(length) > 0:
            entity.nbt = {"height": float(length)}
        if entity is not None and _is_crystal(assetpath):
            _CrystalSpawnHandle(env, entity).GenerationFinished()
