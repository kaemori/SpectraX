import base64
import json

import numpy as np
from js import publishWorldUpdate

from csharpshims.runtime import _generate_layer_singlethread, load_packages
from csharpshims.state import WorldEntity

PACKAGE = load_packages()


def serialize_world(world):
    entities = [
        entity.to_dict() if isinstance(entity, WorldEntity) else entity
        for entity in world.world_entities
    ]
    return {
        "width": world.width,
        "height": world.height,
        "blocks": base64.b64encode(
            np.asarray(world.world_blocks, dtype=np.uint16).tobytes()
        ).decode("ascii"),
        "entities": json.dumps(entities),
    }


async def publish_world_snapshot(world):
    await publishWorldUpdate(json.dumps(serialize_world(world)))


async def generate_world(options_json):
    options = json.loads(options_json)
    world = await _generate_layer_singlethread(
        PACKAGE,
        int(options["layer"]),
        seed=options["seed"],
        runsettings=options["runsettings"],
        is_merc_run=options["is_merc_run"],
        force_modifier=options.get("force_modifier") or None,
        season=options["season"],
        _consolelog=lambda text: print(text, flush=True),
        _on_yield=publish_world_snapshot,
    )
    return json.dumps(serialize_world(world))
