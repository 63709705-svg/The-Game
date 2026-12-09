"""Refresh the bundled resource dependency catalog from an installed Y3 official shop_index."""
import argparse
import hashlib
import json
from pathlib import Path
import zlib

from map_resource_catalog import render_map_catalog


def main():
    assets = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game_dir", type=Path)
    parser.add_argument("--output", type=Path, default=assets / "resource_dependencies.json")
    parser.add_argument("--map-output", type=Path, help="also refresh the map's Lua resource index")
    args = parser.parse_args()
    raw = (args.game_dir / "Package/ExternalResource/shop/shop_index").read_bytes()
    official = json.loads(zlib.decompress(raw))
    bundles, signatures = {}, {}
    for manifest in sorted(assets.glob("*/manifest.json")):
        declared = json.loads(manifest.read_bytes())
        kinds = {}
        for kind in ('model_id', 'terrain_id', 'effect_id', 'icon_id', 'sound_id'):
            if kind not in declared:
                continue
            rows = {}
            ids = declared[kind]
            for resource in ids if isinstance(ids, list) else [ids]:
                paths = []
                for guid in official[kind + 's'][str(resource)]['guid_list']:
                    dependency = official[guid]
                    file = dependency['download_guid']
                    signature = [dependency['md5'], dependency['len']]
                    if signatures.setdefault(file, signature) != signature:
                        raise ValueError(f"conflicting official signatures for {file}")
                    paths.append(file)
                rows[str(resource)] = paths
            kinds[kind] = rows
        bundles[manifest.parent.name] = kinds
    catalog = dict(shop_index_sha256=hashlib.sha256(raw).hexdigest(), bundles=bundles, files=signatures)
    args.output.write_bytes((json.dumps(catalog, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    map_output = args.map_output
    if map_output is None and args.output.resolve() == (assets / "resource_dependencies.json").resolve():
        map_output = assets.parent / "maps/EntryMap/script/mifa_resource_catalog.lua"
    if map_output is not None:
        map_output.write_bytes(render_map_catalog(bundles).encode("utf-8"))


if __name__ == "__main__":
    main()
