import asyncio
import json
import math
import time
from collections import OrderedDict
from pathlib import Path

import numpy as np
import pygame

from csharpshims.state import _serialize_entity_value

BACKGROUND_ENTITY_NAMES = {"holidaytree", "wallflower"}

BACKGROUND = (25, 25, 35)
FLUID_COLOR = (34, 51, 85)
FLUID_IDS_TO_IMAGE = {
    43: "groundwater.png",
    44: "lumalgae.png",
    45: "oil.png",
    46: "sap.png",
    48: "magma.png",
    49: "redsludge.png",
}
BLOCK_ID_TO_BLOCK = {
    0: "air",
    1: "lightrock",
    2: "gravel",
    3: "scrappile",
    4: "trashpile",
    5: "concretetile",
    6: "steeltile",
    7: "glass",
    8: "rubber",
    9: "plastic",
    10: "heatresistantalloy",
    11: "wood",
    12: "sand",
    13: "sandstone",
    14: "infinirock",
    15: "clay",
    16: "soil",
    17: "granite",
    18: "marble",
    19: "limestone",
    20: "bricks",
    21: "scaffolding",
    22: "toxirock",
    23: "grass",
    24: "log",
    25: "leaves",
    26: "snow",
    27: "ice",
    28: "thinice",
    29: "powdersnow",
    30: "heavyrock",
    31: "fungus",
    32: "mushroombody",
    33: "mushroomcap",
    34: "copper",
    35: "ilmenite",
    36: "heatedrock",
    37: "obsidian",
    38: "gabbro",
    39: "mantle",
    40: "crimsongrass",
    41: "mush",
    42: "indestructiblealloy",
}
BACKGROUND_DARKEN = int(255 * 0.5)
BACKGROUND_TILES = [
    "rockBackground",
    "soilBackground",
    "sandBackground",
    "wastelandBackground",
    "grassBackground",
    "iceBackground",
    "fungalBackground",
    "rockBackground",
    "ventsBackground",
    "wwmrBackground",
    "crimsonback",
]
FLUID_ALPHA = 90
STATUS_BACKGROUND = (20, 20, 30)
TILE_SIZE = 8
DETAIL_THRESHOLD = 4.0
ICON_CACHE_LIMIT = 512
ASSET_ROOT = Path("/home/pyodide/terrain-assets")
if not ASSET_ROOT.exists():
    ASSET_ROOT = Path(__file__).resolve().parents[1] / "terrain-assets"

BILINEAR = "bilinear"
NEAREST_NEIGHBOUR = "nearest neighbour"
ZOOM_STEP_FACTOR = 1.25
MIN_ZOOM = 1 / 64
MIN_INTERACTIVE_ZOOM = 1 / 8
MAX_ZOOM = TILE_SIZE * 8


class TerrainRenderer:
    def __init__(self, window_size=(400, 300), consolelog=print):
        self.consolelog = consolelog
        self._warned = set()

        pygame.init()
        self.screen = pygame.display.set_mode(window_size)
        pygame.display.set_caption("Spectra 3")
        self._entities_below = True
        self._force_draw_detail = False
        self._show_ui = True
        self._do_draw_background = True
        self.font = pygame.font.Font(None, 18)
        self.world = None
        self.blocks = None
        self.entities = []
        self.debug_crosses = []
        self._zoom_steps = 0
        self.zoom = 1.0
        self.offset_x = 0.0
        self.offset_y = 0.0
        self.drag_start = None
        self.cursor_position = None
        self.cursor_block = None
        self.hovered_entity = None
        self.search_mode = False
        self.search_text = ""
        self.search_positions = np.empty((0, 2), dtype=np.intp)
        self.search_cache_id = None
        self._search_last_cursor = None
        self._search_last_target = None
        self.highlight_all = False
        self.running = True
        self.blockinfo, self.tile_atlas, self.color_lut, self.alpha_atlas = (
            self._load_assets()
        )
        self.liquid_atlas = self._load_liquid_images()
        self.background_atlas = self._load_background_tiles()
        self.liquid_colors = {
            liquid_id: image.mean(axis=(0, 1)).astype(np.uint8)
            for liquid_id, image in self.liquid_atlas.items()
        }
        self.entity_images = self._load_entity_images()
        self.icon_cache = OrderedDict()

        self._asset_name_cache = {}
        self.allow_interact = True

        self._terrain_surface = None
        self._terrain_state = None
        self._terrain_offset = (0.0, 0.0)

        self._downscale_steps = 0
        self.downscale = 1
        self.upscale_algorithm = BILINEAR
        self._apply_downscale()
        self._dirty_flag = False

        self.last_fps = 0.0

    def _set_zoom_steps(self, steps):
        min_steps = math.ceil(math.log(MIN_ZOOM, ZOOM_STEP_FACTOR))
        max_steps = math.floor(math.log(MAX_ZOOM, ZOOM_STEP_FACTOR))
        self._zoom_steps = min(max(steps, min_steps), max_steps)
        self.zoom = ZOOM_STEP_FACTOR**self._zoom_steps

    def _set_zoom(self, zoom, min_zoom=MIN_ZOOM):
        zoom = min(max(zoom, min_zoom), MAX_ZOOM)
        steps = round(math.log(zoom, ZOOM_STEP_FACTOR))
        self._set_zoom_steps(steps)

    def _warn_once(self, key, message):
        if key not in self._warned:
            self._warned.add(key)
            self.consolelog(message)

    def _apply_downscale(self):
        self._set_zoom_steps(self._zoom_steps)
        window_size = pygame.display.get_window_size()
        render_size = (
            max(round(window_size[0] / self.downscale), 1),
            max(round(window_size[1] / self.downscale), 1),
        )
        old_size = self._viewport_size if self.drag_start is not None else None
        self._viewport_size = render_size
        self.doublebuffer = pygame.Surface((render_size[0] + 2, render_size[1] + 2))
        self._presentation_margin = (
            max(round(window_size[0] / render_size[0]), 1),
            max(round(window_size[1] / render_size[1]), 1),
        )
        presentation_size = (
            window_size[0] + 2 * self._presentation_margin[0],
            window_size[1] + 2 * self._presentation_margin[1],
        )
        self._presentation_surface = pygame.Surface(presentation_size)
        if old_size is not None:
            start, *rest = self.drag_start
            self.drag_start = (
                [
                    start[0] * render_size[0] / old_size[0],
                    start[1] * render_size[1] / old_size[1],
                ],
                *rest,
            )

    def _adjusted_zoom(self):
        return self.zoom / self.downscale

    def _load_assets(self):
        blockinfo = dict(BLOCK_ID_TO_BLOCK)
        atlas = np.zeros((43, TILE_SIZE, TILE_SIZE, 3), dtype=np.uint8)
        alpha_atlas = np.full((43, TILE_SIZE, TILE_SIZE), 255, dtype=np.uint8)

        for block_id, name in BLOCK_ID_TO_BLOCK.items():
            if block_id == 0:
                continue
            if block_id >= len(atlas):
                self._warn_once(
                    ("atlas-size", block_id),
                    f"<renderer> block id {block_id} is outside the atlas; increase its size",
                )
                continue
            image_path = ASSET_ROOT / "blocks" / f"{name}.png"
            if not image_path.exists():
                atlas[block_id] = self._fallback_tile(block_id)
                continue
            image = pygame.image.load(str(image_path)).convert_alpha()
            image = self._tile_crop(image)
            image = pygame.transform.smoothscale(image, (TILE_SIZE, TILE_SIZE))

            alpha_atlas[block_id] = pygame.surfarray.array_alpha(image)

            tile = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
            tile.fill((*BACKGROUND, 255))
            tile.blit(image, (0, 0))
            atlas[block_id] = pygame.surfarray.array3d(tile)

        colors = np.mean(atlas, axis=(1, 2)).astype(np.uint8)
        return blockinfo, atlas, colors, alpha_atlas

    def _load_liquid_images(self):
        liquid_atlas = {}
        for liquid_id, filename in FLUID_IDS_TO_IMAGE.items():
            image_path = ASSET_ROOT / "liquids" / filename
            image = pygame.image.load(str(image_path)).convert_alpha()
            image = pygame.transform.smoothscale(image, (TILE_SIZE, TILE_SIZE))
            liquid_atlas[liquid_id] = pygame.surfarray.array3d(image)
        return liquid_atlas

    def _load_background_tiles(self):
        tiles = {}
        for name in set(BACKGROUND_TILES):
            image_path = ASSET_ROOT / "backgrounds" / f"{name}.png"
            if not image_path.exists():
                self._warn_once(
                    ("no-bg", name), f"<renderer> missing background {image_path}"
                )
                continue
            image = pygame.image.load(str(image_path)).convert_alpha()
            image = self._tile_crop(image)
            image = pygame.transform.smoothscale(image, (TILE_SIZE, TILE_SIZE))
            tile = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
            tile.fill((*BACKGROUND, 255))
            tile.blit(image, (0, 0))
            tile.fill(
                (BACKGROUND_DARKEN, BACKGROUND_DARKEN, BACKGROUND_DARKEN),
                special_flags=pygame.BLEND_RGB_MULT,
            )
            tiles[name] = pygame.surfarray.array3d(tile)
        return tiles

    @staticmethod
    def _fallback_tile(block_id):
        color = (
            62 + block_id * 47 % 112,
            66 + block_id * 29 % 106,
            58 + block_id * 17 % 88,
        )
        return np.full((TILE_SIZE, TILE_SIZE, 3), color, dtype=np.uint8)

    @staticmethod
    def _tile_crop(image):
        width, height = image.get_size()
        if width < TILE_SIZE or height < TILE_SIZE:
            return image

        alpha = pygame.surfarray.array_alpha(image)
        transparent = (alpha == 0).astype(np.int32)
        integral = np.pad(transparent, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
        best = (0, 0)
        best_count = TILE_SIZE * TILE_SIZE + 1
        perfect = []
        for top in range(height - TILE_SIZE + 1):
            for left in range(width - TILE_SIZE, -1, -1):
                right, bottom = left + TILE_SIZE, top + TILE_SIZE
                count = (
                    integral[right, bottom]
                    - integral[left, bottom]
                    - integral[right, top]
                    + integral[left, top]
                )
                if count < best_count:
                    best_count = count
                    best = (left, top)
                if count == 0:
                    perfect.append((left, top))
        if perfect:
            best = next(
                (point for point in perfect if point[0] == point[1]), perfect[0]
            )
        return image.subsurface((*best, TILE_SIZE, TILE_SIZE)).copy()

    def _load_entity_images(self):
        manifest_path = ASSET_ROOT / "manifest.json"
        if not manifest_path.exists():
            self.consolelog(f"<renderer> manifest not found!")
            return {}
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        image_dir = ASSET_ROOT / "entities"
        images = {}
        for name in manifest.get("entities", []):
            image_path = image_dir / f"{name}.png"
            if image_path.exists():
                images[name.lower()] = pygame.image.load(
                    str(image_path)
                ).convert_alpha()
            else:
                self.consolelog(f"<renderer> missing image for {image_path}")
        return images

    def set_world(self, world):
        self._warned.clear()
        self.search_text = ""
        self.update_world(world)
        self.fit_to_window()
        self._dirty_flag = True

    def update_world(self, world):
        self.world = world
        self.blocks = np.asarray(world.world_blocks)
        self.entities = getattr(world, "world_entities", []) or []
        self.debug_crosses = getattr(world, "debug_crosses", []) or []
        self.search_positions = np.empty((0, 2), dtype=np.intp)
        self.search_cache_id = None
        self._search_last_cursor = None
        self._search_last_target = None
        self._asset_name_cache.clear()
        self._terrain_surface = None
        self._terrain_state = None
        self._terrain_offset = (0.0, 0.0)
        self._update_cursor_block()

    def fit_to_window(self, _reset_zoom=True):
        if self.blocks is None:
            return
        screen_width, screen_height = self._viewport_size
        world_width, world_height = self.blocks.shape
        if _reset_zoom:
            self._set_zoom(
                max(
                    min(screen_width / world_width, screen_height / world_height),
                    MIN_ZOOM,
                )
                * self.downscale
            )
        self.offset_x = (world_width - screen_width / self._adjusted_zoom()) / 2
        self.offset_y = (world_height - screen_height / self._adjusted_zoom()) / 2

    def handle_event(self, event):
        if event.type == pygame.QUIT:
            self.running = False

        if not self.allow_interact:
            return

        scale_x = self._viewport_size[0] / self.screen.get_width()
        scale_y = self._viewport_size[1] / self.screen.get_height()
        adjusted_pos = getattr(event, "pos", (0, 0))
        adjusted_pos = [adjusted_pos[0] * scale_x, adjusted_pos[1] * scale_y]

        old_dirty = self._dirty_flag
        self._dirty_flag = True
        if event.type == pygame.KEYDOWN:
            self._handle_key(event)
        elif event.type == pygame.MOUSEBUTTONDOWN:
            self.cursor_position = adjusted_pos
            if event.button == 1:
                self.drag_start = (adjusted_pos, self.offset_x, self.offset_y)
            elif event.button == 4:
                self.zoom_at(adjusted_pos, 1.25)
            elif event.button == 5:
                self.zoom_at(adjusted_pos, 1 / 1.25)
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self.drag_start = None
        elif event.type == pygame.MOUSEMOTION:
            self.cursor_position = adjusted_pos
            if self.drag_start is not None:
                start, start_x, start_y = self.drag_start
                self.offset_x = (
                    start_x - (adjusted_pos[0] - start[0]) / self._adjusted_zoom()
                )
                self.offset_y = (
                    start_y + (adjusted_pos[1] - start[1]) / self._adjusted_zoom()
                )
            self._update_cursor_block()
        elif event.type == pygame.MOUSEWHEEL:
            position = getattr(event, "pos", None) or pygame.mouse.get_pos()
            position = (position[0] * scale_x, position[1] * scale_y)
            self.cursor_position = position
            self.zoom_at(position, 1.25**event.y)
        else:
            self._dirty_flag = old_dirty or False

    def _handle_key(self, event):
        if event.key == pygame.K_r:
            self.fit_to_window()
        elif event.key == pygame.K_q:
            self._force_draw_detail = not self._force_draw_detail
        elif event.key == pygame.K_z:
            self._do_draw_background = not self._do_draw_background
        elif event.key == pygame.K_e:
            self._entities_below = not self._entities_below
        elif event.key == pygame.K_t:
            self._show_ui = not self._show_ui
        elif event.key == pygame.K_LEFTBRACKET:
            self._downscale_steps = max(self._downscale_steps - 1, 0)
            self.downscale = round(1.0 + self._downscale_steps * 0.1, 2)
            self._apply_downscale()
        elif event.key == pygame.K_RIGHTBRACKET:
            self._downscale_steps = min(self._downscale_steps + 1, 40)
            self.downscale = round(1.0 + self._downscale_steps * 0.1, 2)
            self._apply_downscale()
        elif event.key == pygame.K_EQUALS:
            self.upscale_algorithm = (
                BILINEAR
                if self.upscale_algorithm is NEAREST_NEIGHBOUR
                else NEAREST_NEIGHBOUR
            )
        elif event.key == pygame.K_f:
            self.search_mode = not self.search_mode
            self.search_text = ""
            self.search_cache_id = None
            self._search_last_cursor = None
            self._search_last_target = None
        elif event.key == pygame.K_g:
            self.highlight_all = not self.highlight_all
        elif self.search_mode:
            if event.key == pygame.K_BACKSPACE:
                self.search_text = self.search_text[:-1]
                self.search_cache_id = None
                self._search_last_cursor = None
            elif event.unicode.isdigit():
                if len(self.search_text) >= 2:
                    self.search_text = ""
                self.search_text += event.unicode
                self.search_cache_id = None
                self._search_last_cursor = None

    def zoom_at(self, position, factor):
        screen_height = self._viewport_size[1]
        mouse_x, mouse_y = position
        world_x = self.offset_x + mouse_x / self._adjusted_zoom()
        world_y = self.offset_y + (screen_height - mouse_y) / self._adjusted_zoom()
        self._set_zoom(
            self.zoom * factor,
            min_zoom=MIN_INTERACTIVE_ZOOM,
        )
        self.offset_x = world_x - mouse_x / self._adjusted_zoom()
        self.offset_y = world_y - (screen_height - mouse_y) / self._adjusted_zoom()

    def _update_cursor_block(self):
        if self.cursor_position is None or self.blocks is None:
            self.cursor_block = None
            return
        screen_height = self._viewport_size[1]
        mouse_x, mouse_y = self.cursor_position
        x = int(self.offset_x + mouse_x / self._adjusted_zoom())
        y = int(self.offset_y + (screen_height - 1 - mouse_y) / self._adjusted_zoom())
        width, height = self.blocks.shape
        self.cursor_block = (x, y) if 0 <= x < width and 0 <= y < height else None

    def render(self):
        camera_offset_x, camera_offset_y = self.offset_x, self.offset_y
        shift_x = shift_y = 0
        if self.blocks is not None:
            self._update_cursor_block()
            adjusted_zoom = self._adjusted_zoom()
            render_offset_x = round(camera_offset_x * adjusted_zoom) / adjusted_zoom
            render_offset_y = round(camera_offset_y * adjusted_zoom) / adjusted_zoom
            scale_x = self.screen.get_width() / self._viewport_size[0]
            scale_y = self.screen.get_height() / self._viewport_size[1]
            shift_x = round(
                (render_offset_x - camera_offset_x) * adjusted_zoom * scale_x
            )
            shift_y = round(
                (camera_offset_y - render_offset_y) * adjusted_zoom * scale_y
            )
            self.offset_x = render_offset_x - 1 / adjusted_zoom
            self.offset_y = render_offset_y - 1 / adjusted_zoom

        self.doublebuffer.fill(BACKGROUND)
        if self.blocks is None:
            self.screen.fill(BACKGROUND)
            self._draw_status("Generate a world to view terrain")
            self._draw_fps()
            pygame.display.flip()
            return

        screen_width, screen_height = self.doublebuffer.get_size()
        self._draw_layer_background(screen_width, screen_height)
        self._update_terrain_surface(screen_width, screen_height)

        if self._entities_below:
            self._draw_entities(screen_width, screen_height)
        self.doublebuffer.blit(self._terrain_surface, (0, 0))
        if not self._entities_below:
            self._draw_entities(screen_width, screen_height)
        self._draw_debug_crosses(screen_width, screen_height)
        self._draw_search(screen_width, screen_height)

        if self.upscale_algorithm == BILINEAR:
            pygame.transform.scale(
                self.doublebuffer,
                self._presentation_surface.get_size(),
                dest_surface=self._presentation_surface,
            )
        elif self.upscale_algorithm == NEAREST_NEIGHBOUR:
            pygame.transform.smoothscale(
                self.doublebuffer,
                self._presentation_surface.get_size(),
                dest_surface=self._presentation_surface,
            )
        else:
            raise ValueError("unknown upscale identifier passed")
        self.offset_x, self.offset_y = camera_offset_x, camera_offset_y
        self.screen.fill(BACKGROUND)
        self.screen.blit(
            self._presentation_surface,
            (
                -self._presentation_margin[0] + shift_x,
                -self._presentation_margin[1] + shift_y,
            ),
        )
        if self._show_ui:
            self._draw_entity_status()
            self._draw_status(self._status_text())
        self._draw_fps()
        pygame.display.flip()

    def _draw_layer_background(self, screen_width, screen_height):
        if not self._do_draw_background or self.blocks is None:
            return
        tile = self.background_atlas[BACKGROUND_TILES[self.world.biome_depth]]

        world_width, world_height = self.blocks.shape
        cols = np.arange(screen_width)
        rows = np.arange(screen_height)
        world_x_float = self.offset_x + cols / self._adjusted_zoom()
        world_y_float = (
            self.offset_y + (screen_height - 1 - rows) / self._adjusted_zoom()
        )

        in_x = np.flatnonzero((world_x_float >= 0) & (world_x_float < world_width))
        in_y = np.flatnonzero((world_y_float >= 0) & (world_y_float < world_height))
        if not len(in_x) or not len(in_y):
            return
        c0, c1 = in_x[0], in_x[-1] + 1
        r0, r1 = in_y[0], in_y[-1] + 1

        detail_mode = (
            self._force_draw_detail or self._adjusted_zoom() >= DETAIL_THRESHOLD
        )
        if not detail_mode:
            color = tile.mean(axis=(0, 1)).astype(np.uint8)
            self.doublebuffer.fill(
                tuple(int(c) for c in color), (c0, r0, c1 - c0, r1 - r0)
            )
            return

        fx = world_x_float[c0:c1]
        fy = world_y_float[r0:r1]
        tile_x = np.minimum(
            ((fx - np.floor(fx)) * TILE_SIZE).astype(np.intp), TILE_SIZE - 1
        )
        tile_y = (
            TILE_SIZE
            - 1
            - np.minimum(
                ((fy - np.floor(fy)) * TILE_SIZE).astype(np.intp), TILE_SIZE - 1
            )
        )
        pixels = tile[tile_x[:, None], tile_y[None, :]]

        sub = self.doublebuffer.subsurface((c0, r0, c1 - c0, r1 - r0))
        pygame.surfarray.blit_array(sub, pixels)

    def _update_terrain_surface(self, screen_width, screen_height):
        detail_mode = (
            self._force_draw_detail or self._adjusted_zoom() >= DETAIL_THRESHOLD
        )
        state = (
            self._adjusted_zoom(),
            screen_width,
            screen_height,
            id(self.blocks),
            detail_mode,
        )

        if self._terrain_surface is None or state != self._terrain_state:
            self._terrain_surface = self._render_terrain_rect(
                screen_width, screen_height
            )
            self._terrain_state = state
            self._terrain_offset = (self.offset_x, self.offset_y)
            return

        old_offset_x, old_offset_y = self._terrain_offset
        dx = round((old_offset_x - self.offset_x) * self._adjusted_zoom())
        dy = round((self.offset_y - old_offset_y) * self._adjusted_zoom())
        if dx == 0 and dy == 0:
            return
        if abs(dx) >= screen_width or abs(dy) >= screen_height:
            self._terrain_surface = self._render_terrain_rect(
                screen_width, screen_height
            )
            self._terrain_state = state
            self._terrain_offset = (self.offset_x, self.offset_y)
            return

        self._terrain_surface.scroll(dx, dy)
        if dx > 0:
            self._paint_terrain_rect(0, dx, 0, screen_height, screen_height)
        elif dx < 0:
            self._paint_terrain_rect(
                screen_width + dx, screen_width, 0, screen_height, screen_height
            )
        if dy > 0:
            self._paint_terrain_rect(0, screen_width, 0, dy, screen_height)
        elif dy < 0:
            self._paint_terrain_rect(
                0, screen_width, screen_height + dy, screen_height, screen_height
            )

        self._terrain_offset = (
            old_offset_x - dx / self._adjusted_zoom(),
            old_offset_y + dy / self._adjusted_zoom(),
        )

    def _compute_terrain_block(
        self, col_start, col_end, row_start, row_end, screen_height
    ):
        world_width, world_height = self.blocks.shape
        cols = np.arange(col_start, col_end)
        rows = np.arange(row_start, row_end)
        world_x_float = self.offset_x + cols / self._adjusted_zoom()
        world_y_float = (
            self.offset_y + (screen_height - 1 - rows) / self._adjusted_zoom()
        )
        world_x = np.floor(world_x_float).astype(np.intp)
        world_y = np.floor(world_y_float).astype(np.intp)
        visible_x = (world_x >= 0) & (world_x < world_width)
        visible_y = (world_y >= 0) & (world_y < world_height)
        np.clip(world_x, 0, world_width - 1, out=world_x)
        np.clip(world_y, 0, world_height - 1, out=world_y)
        ids = self.blocks[world_x[:, None], world_y[None, :]]

        detail_mode = (
            self._force_draw_detail or self._adjusted_zoom() >= DETAIL_THRESHOLD
        )
        if detail_mode:
            frac_x = world_x_float - np.floor(world_x_float)
            frac_y = world_y_float - np.floor(world_y_float)
            tile_x = np.minimum((frac_x * TILE_SIZE).astype(np.intp), TILE_SIZE - 1)
            tile_y = (
                TILE_SIZE
                - 1
                - np.minimum((frac_y * TILE_SIZE).astype(np.intp), TILE_SIZE - 1)
            )
            block_ids = np.minimum(ids, len(self.tile_atlas) - 1)
            pixels = self.tile_atlas[block_ids, tile_x[:, None], tile_y[None, :]].copy()
            tex_alpha = self.alpha_atlas[block_ids, tile_x[:, None], tile_y[None, :]]
        else:
            pixels = self.color_lut[np.minimum(ids, len(self.color_lut) - 1)].copy()
            tex_alpha = 255

        has_fluid = bool(np.any(ids >= 43))
        if has_fluid:
            pixels[ids >= 43] = FLUID_COLOR
            present_liquids = np.unique(ids[ids >= 43])
            if detail_mode:
                for liquid_id in present_liquids:
                    image = self.liquid_atlas.get(int(liquid_id))
                    if image is None:
                        continue
                    mask = ids == liquid_id
                    texture_pixels = image[tile_x[:, None], tile_y[None, :]]
                    pixels[mask] = texture_pixels[mask]
            else:
                for liquid_id in present_liquids:
                    color = self.liquid_colors.get(int(liquid_id))
                    if color is not None:
                        pixels[ids == liquid_id] = color

        visible = visible_x[:, None] & visible_y[None, :]
        alpha = np.where(ids >= 43, FLUID_ALPHA, tex_alpha).astype(np.uint16)
        alpha = np.where((ids == 0) | ~visible, 0, alpha).astype(np.uint8)
        return pixels, alpha

    def _render_terrain_rect(self, screen_width, screen_height):
        pixels, alpha = self._compute_terrain_block(
            0, screen_width, 0, screen_height, screen_height
        )
        surface = pygame.Surface((screen_width, screen_height), pygame.SRCALPHA, 32)
        pygame.surfarray.blit_array(surface, pixels)
        surface_alpha = pygame.surfarray.pixels_alpha(surface)
        surface_alpha[:] = alpha
        del surface_alpha
        return surface

    def _paint_terrain_rect(
        self, col_start, col_end, row_start, row_end, screen_height
    ):
        if col_end <= col_start or row_end <= row_start:
            return
        pixels, alpha = self._compute_terrain_block(
            col_start, col_end, row_start, row_end, screen_height
        )
        sub = self._terrain_surface.subsurface(
            (col_start, row_start, col_end - col_start, row_end - row_start)
        )
        pygame.surfarray.blit_array(sub, pixels)
        sub_alpha = pygame.surfarray.pixels_alpha(sub)
        sub_alpha[:] = alpha
        del sub_alpha

    def _parse_entity(self, entity):
        if isinstance(entity, dict):
            asset = entity.get("assetpath") or entity.get("id") or entity.get("name")
            transform = entity.get("transform", {})
            position = transform.get("position", entity.get("position", ()))
            rotation = transform.get("rotation", entity.get("rotation_deg", 0.0))
            flipped = transform.get("isFlipped", entity.get("is_flipped", False))
            nbt = entity.get("nbt", {})
            transform_scale = transform.get("scale")
        else:
            asset = getattr(entity, "assetpath", None)
            position = getattr(entity, "position", ())
            rotation = getattr(entity, "rotation", 0.0)
            flipped = getattr(entity, "is_flipped", False)
            nbt = getattr(entity, "nbt", {})
            transform_scale = getattr(entity, "scale", None)

        if not asset:
            self._warn_once(
                ("no-asset", id(entity)),
                f"entity has no assetpath: {str(entity)[:120]}",
            )
            return None

        if asset == "grabberplant" or asset == "grabbershroom":
            return None

        if isinstance(position, dict):
            position = (position.get("x", 0), position.get("y", 0))
        if not position or len(position) < 2:
            return None

        cached = self._asset_name_cache.get(id(entity))
        if cached is not None and cached[0] == asset:
            asset_name = cached[1]
        else:
            asset_name = Path(str(asset)).stem.lower()
            self._asset_name_cache[id(entity)] = (asset, asset_name)

        image = self.entity_images.get(asset_name)
        if image is None and asset_name not in ("background", "back"):
            self._warn_once(
                ("no-texture", asset_name),
                f"no texture for entity '{asset_name}'",
            )
            return None

        nbt = nbt if isinstance(nbt, dict) else {}
        entity_scale = (
            nbt.get("scale", (1.0, 1.0, 1.0))
            if transform_scale is None
            else transform_scale
        )
        if isinstance(entity_scale, dict):
            entity_scale = (
                entity_scale.get("x", 1.0),
                entity_scale.get("y", 1.0),
                entity_scale.get("z", 1.0),
            )
        if len(entity_scale) < 2:
            entity_scale = (1.0, 1.0, 1.0)
        color = nbt.get("color")
        if color is not None and len(color) < 3:
            color = None
        height = nbt.get("height")
        if height is None:
            sprite_renderer = nbt.get("components", {}).get("SpriteRenderer", {})
            size = sprite_renderer.get("size")
            if isinstance(size, dict):
                height = size.get("y")
            elif isinstance(size, (list, tuple)) and len(size) > 1:
                height = size[1]
        try:
            height = float(height) if height is not None else None
        except (TypeError, ValueError):
            height = None
        if height is not None and (not np.isfinite(height) or height <= 0):
            height = None

        return (
            asset_name,
            image,
            float(position[0]),
            float(position[1]),
            float(rotation),
            bool(flipped) or float(entity_scale[0]) < 0,
            abs(float(entity_scale[0])),
            abs(float(entity_scale[1])),
            tuple(float(channel) for channel in color[:4]) if color else None,
            nbt,
            height,
        )

    def _draw_entities(self, screen_width, screen_height):
        self.hovered_entity = None
        scale = self._adjusted_zoom() / TILE_SIZE
        ww, wh = self.blocks.shape
        half_w, half_h = ww / 2 + 1, wh / 2 + 1

        margin = 8
        visible_left = self.offset_x - half_w - margin
        visible_right = (
            self.offset_x + screen_width / self._adjusted_zoom() - half_w + margin
        )
        visible_bottom = self.offset_y - half_h - margin
        visible_top = (
            self.offset_y + screen_height / self._adjusted_zoom() - half_h + margin
        )

        visible = []
        for entity in self.entities:
            data = self._parse_entity(entity)
            if data is None:
                continue
            raw_x, raw_y = data[2], data[3]
            if not (
                visible_left <= raw_x <= visible_right
                and visible_bottom <= raw_y <= visible_top
            ):
                continue
            visible.append((entity, data))

        visible.sort(
            key=lambda pair: (0 if pair[1][0] in BACKGROUND_ENTITY_NAMES else 1)
        )

        for entity, data in visible:
            (
                name,
                image,
                world_x,
                world_y,
                rotation,
                flipped,
                scale_x,
                scale_y,
                color,
                nbt,
                target_height,
            ) = data
            if image is None:
                continue
            entity_position = (world_x, world_y)
            if target_height is not None:
                scale_y *= target_height * TILE_SIZE / image.get_height()
            world_x += half_w
            world_y += half_h
            width = max(round(image.get_width() * scale * scale_x), 2)
            height = max(round(image.get_height() * scale * scale_y), 2)
            cache_key = (
                name,
                width,
                height,
                round(rotation, 3),
                flipped,
                color,
            )
            sprite = self.icon_cache.get(cache_key)
            if sprite is not None:
                self.icon_cache.move_to_end(cache_key)
            else:
                sprite = pygame.transform.scale(image, (width, height))
                if flipped:
                    sprite = pygame.transform.flip(sprite, True, False)
                if color is not None:
                    tint = tuple(
                        max(0, min(255, round(channel * 255))) for channel in color
                    )
                    if len(tint) == 3:
                        tint = (*tint, 255)
                    sprite.fill(tint, special_flags=pygame.BLEND_RGBA_MULT)
                if rotation:
                    sprite = pygame.transform.rotate(sprite, rotation)
                if len(self.icon_cache) >= ICON_CACHE_LIMIT:
                    self.icon_cache.popitem(last=False)
                self.icon_cache[cache_key] = sprite
            x = round((world_x - self.offset_x) * self._adjusted_zoom())
            y = round(screen_height - (world_y - self.offset_y) * self._adjusted_zoom())
            if (
                -sprite.get_width() <= x <= screen_width
                and -sprite.get_height() <= y <= screen_height
            ):
                rect = sprite.get_rect(center=(x, y))
                self.doublebuffer.blit(sprite, rect)
                if self.cursor_position is not None and rect.collidepoint(
                    (self.cursor_position[0] + 1, self.cursor_position[1] + 1)
                ):
                    local_x = self.cursor_position[0] + 1 - rect.left
                    local_y = self.cursor_position[1] + 1 - rect.top
                    if sprite.get_at((local_x, local_y))[3] > 0:
                        self.hovered_entity = {
                            "name": name,
                            "position": entity_position,
                            "rotation": rotation,
                            "flipped": flipped,
                            "scale": (scale_x, scale_y),
                            "nbt": nbt,
                        }

    def _draw_entity_status(self):
        if self.hovered_entity is None:
            return
        entity = self.hovered_entity

        position = entity["position"]
        scale_x, scale_y = entity["scale"]
        text = (
            f"{entity['name']}  pos=({position[0]:.2f}, {position[1]:.2f})  "
            f"rot={entity['rotation']:.2f}  flipped={entity['flipped']}  "
            f"scale=({scale_x:.2f}, {scale_y:.2f})"
        )
        if entity["nbt"]:
            try:
                nbt_text = json.dumps(
                    _serialize_entity_value(entity["nbt"]),
                    ensure_ascii=True,
                    separators=(",", ":"),
                )
                text += f"   NBT={nbt_text}"
            except TypeError:
                text += "   Failed to serialize existing NBT data"

        max_width = max(self.screen.get_width() - 28, 1)
        lines = []
        line = ""
        for character in text:
            if line and self.font.size(line + character)[0] > max_width:
                lines.append(line)
                line = character
            else:
                line += character
        if line:
            lines.append(line)

        max_lines = min(
            6,
            max((self.screen.get_height() - 56) // self.font.get_linesize(), 1),
        )
        if len(lines) > max_lines:
            lines = lines[:max_lines]
            last_line = lines[-1].rstrip()
            while last_line and self.font.size(last_line + "...")[0] > max_width:
                last_line = last_line[:-1]
            lines[-1] = last_line + "..."
        labels = [self.font.render(line, True, (235, 235, 240)) for line in lines]
        line_height = self.font.get_linesize()
        content_width = max(label.get_width() for label in labels)
        content_height = len(labels) * line_height
        bounds = pygame.Rect(
            8,
            self.screen.get_height() - 42 - content_height,
            min(content_width, max(self.screen.get_width() - 16, 1)),
            content_height,
        )
        pygame.draw.rect(self.screen, STATUS_BACKGROUND, bounds.inflate(12, 8))
        for index, label in enumerate(labels):
            self.screen.blit(label, (bounds.left, bounds.top + index * line_height))

    def _draw_debug_crosses(self, screen_width, screen_height):
        arm = max(4, round(self._adjusted_zoom() * 2))
        line_width = max(1, round(self._adjusted_zoom() / 3))
        for cross in self.debug_crosses:
            if isinstance(cross, dict):
                cross = cross.get("position", (cross.get("x", 0), cross.get("y", 0)))
            if len(cross) < 2:
                continue
            x = round((float(cross[0]) + 0.5 - self.offset_x) * self._adjusted_zoom())
            y = round(
                screen_height
                - (float(cross[1]) + 0.5 - self.offset_y) * self._adjusted_zoom()
            )
            if -arm <= x <= screen_width + arm and -arm <= y <= screen_height + arm:
                pygame.draw.line(
                    self.doublebuffer,
                    (255, 51, 51),
                    (x - arm, y),
                    (x + arm, y),
                    line_width,
                )
                pygame.draw.line(
                    self.doublebuffer,
                    (255, 51, 51),
                    (x, y - arm),
                    (x, y + arm),
                    line_width,
                )

    def _search_target(self):
        if not self.search_text:
            return None
        block_id = int(self.search_text)
        if self.search_cache_id != block_id:
            self.search_cache_id = block_id
            self.search_positions = np.argwhere(self.blocks == block_id)
            self._search_last_cursor = None
        if not len(self.search_positions) or self.cursor_block is None:
            self._search_last_cursor = self.cursor_block
            self._search_last_target = None
            return None
        if self.cursor_block == self._search_last_cursor:
            return self._search_last_target
        distance = ((self.search_positions - np.asarray(self.cursor_block)) ** 2).sum(
            axis=1
        )
        target = tuple(int(value) for value in self.search_positions[distance.argmin()])
        self._search_last_cursor = self.cursor_block
        self._search_last_target = target
        return target

    def _draw_search(self, screen_width, screen_height):
        if not self.search_mode or not self.search_text:
            return
        if self.highlight_all:
            radius = max(2, round(self._adjusted_zoom() / 2))
            for block_x, block_y in self.search_positions:
                x = round((int(block_x) + 0.5 - self.offset_x) * self._adjusted_zoom())
                y = round(
                    screen_height
                    - (int(block_y) + 0.5 - self.offset_y) * self._adjusted_zoom()
                )
                if (
                    -radius <= x <= screen_width + radius
                    and -radius <= y <= screen_height + radius
                ):
                    pygame.draw.circle(
                        self.doublebuffer, (153, 153, 51), (x, y), radius, 1
                    )
        target = self._search_target()
        if target is not None and self.cursor_position is not None:
            x = round((target[0] + 0.5 - self.offset_x) * self._adjusted_zoom())
            y = round(
                screen_height
                - (target[1] + 0.5 - self.offset_y) * self._adjusted_zoom()
            )
            pygame.draw.line(
                self.doublebuffer,
                (255, 255, 51),
                (self.cursor_position[0] + 1, self.cursor_position[1] + 1),
                (x, y),
                2,
            )
            pygame.draw.circle(
                self.doublebuffer,
                (255, 255, 51),
                (x, y),
                max(4, round(self._adjusted_zoom() / 2)),
                2,
            )

    def _status_text(self):
        mode = (
            "detail (forced)"
            if self._force_draw_detail
            else (
                "detail"
                if self._force_draw_detail or self._adjusted_zoom() >= DETAIL_THRESHOLD
                else "overview"
            )
        )
        if self.cursor_block is None:
            text = f"zoom={self._adjusted_zoom():.2f}px/block  mode={mode}"
        else:
            x, y = self.cursor_block
            block_id = int(self.blocks[x, y])
            tile_name = self.blockinfo.get(block_id, f"unknown({block_id})")
            if block_id >= 43:
                tile_name = FLUID_IDS_TO_IMAGE[block_id].split(".")[0]
            text = f"zoom={self._adjusted_zoom():.2f}px/block  pos=({x},{y})  tile={tile_name} ({block_id})  mode={mode}"
        if self.search_mode:
            text += f"  |  F search id: {self.search_text or '__'}  G highlight"
            if self.search_text:
                target = self._search_target()
                if not len(self.search_positions):
                    text += "  not found"
                elif target is None:
                    text += "  move cursor over world"
                else:
                    text += f"  nearest=({target[0]},{target[1]})"
        if not self.allow_interact:
            text += "    (interaction disabled)"
        return text

    def _draw_status(self, text):
        label = self.font.render(text, True, (235, 235, 240))
        if label.get_width() > self.screen.get_width() - 16:
            label = pygame.transform.scale(
                label, (self.screen.get_width() - 16, label.get_height())
            )
        bounds = label.get_rect(bottomleft=(8, self.screen.get_height() - 8))
        pygame.draw.rect(self.screen, STATUS_BACKGROUND, bounds.inflate(12, 8))
        self.screen.blit(label, bounds)

    def _draw_fps(self):
        text = f"{self.last_fps:.0f} FPS"
        if self.downscale != 1:
            text += f" (DOWNSCALED {self.downscale}x, {self.upscale_algorithm})"
        label = self.font.render(text, True, (235, 235, 240))
        bounds = label.get_rect(topright=(self.screen.get_width() - 8, 8))
        pygame.draw.rect(self.screen, STATUS_BACKGROUND, bounds.inflate(12, 8))
        self.screen.blit(label, bounds)

    async def run(self):
        last_time = time.perf_counter()
        while self.running:
            for event in pygame.event.get():
                self.handle_event(event)
            if self._dirty_flag:
                self.consolelog("dirty! " + str(time.time()))
                self.render()
                self._dirty_flag = False
            else:
                self._draw_fps()
                pygame.display.flip()

            now = time.perf_counter()
            dt = now - last_time
            last_time = now
            if dt > 0:
                self.last_fps = 1.0 / dt

            await asyncio.sleep(1 / 60)
        pygame.quit()
