"""Render the map's typed lookup from the verified Y3 bundle dependencies."""


def render_map_catalog(bundles):
    kinds = {}
    for bundle in bundles.values():
        for kind, rows in bundle.items():
            kinds.setdefault(kind, set()).update(int(key) for key in rows)
    lines = ["-- Bundled Y3 IDs. Generated from the official resource dependency catalog.", "return {"]
    for kind, ids in sorted(kinds.items()):
        lines.append(f"    {kind} = {{")
        lines.extend(f"        [{key}] = true," for key in sorted(ids))
        lines.append("    },")
    lines.append("}")
    return "\n".join(lines) + "\n"
