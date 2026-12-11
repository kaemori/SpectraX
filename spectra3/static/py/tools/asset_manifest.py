import argparse
import json
from pathlib import Path

ASSET_CATEGORIES = ("blocks", "entities", "liquids", "backgrounds")


def regenerate_manifest(asset_root):
    asset_root = Path(asset_root)
    manifest_path = asset_root / "manifest.json"

    manifest = {}
    for category in ASSET_CATEGORIES:
        image_dir = asset_root / category
        if not image_dir.is_dir():
            raise FileNotFoundError(f"Terrain asset directory not found: {image_dir}")

        available = {path.stem for path in image_dir.glob("*.png")}
        manifest[category] = sorted(list(available))

    manifest_path.write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )


def main():
    default_root = Path(__file__).resolve().parents[2] / "terrain-assets"
    print(default_root)
    regenerate_manifest(default_root)


if __name__ == "__main__":
    main()
