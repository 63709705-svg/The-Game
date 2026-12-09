"""Read unmodified Y3 PNGs and compare registered tints on the submitted ground outlines."""
from pathlib import Path
import json
import runpy

import numpy as np
from PIL import Image


HERE = Path(__file__).resolve().parent
SHORT_ROOM = HERE.parent / "机制短房"
CAPTURES = SHORT_ROOM / "正式预警实机"
DARK = (30, 22, 32)
ORANGE = (255, 158, 44)
VIOLET = (237, 117, 240)


def sample_line(img, a, b, core, count):
    """Require exact native RGB at the target and exact edge RGB on the same cross-section."""
    normal = np.array([a[1] - b[1], b[0] - a[0]]) / np.linalg.norm(b - a)
    visible = edged = 0
    for t in (np.arange(count) + .5) / count:
        xy = a + (b - a) * t
        samples = np.rint(xy + np.arange(-5, 6)[:, None] * normal).astype(int)
        colors = img[samples[:, 1], samples[:, 0]]
        cores = np.flatnonzero(np.all(colors == core, axis=1))
        edges = np.flatnonzero(np.all(colors == DARK, axis=1))
        visible += bool(len(cores))
        edged += bool(len(cores) and len(edges) and np.min(np.abs(cores[:, None] - edges)) <= 3)
    return {"sections": count, "exact_core": visible, "core_with_dark_border": edged}


def main():
    views, submitted = runpy.run_path(str(SHORT_ROOM / "复核预警实像.py"))["read_view"](CAPTURES)
    rows = []
    for view in views:
        label = view["label"]
        img = np.asarray(Image.open(CAPTURES / f"frost_{view['run']}_p1_{label}.png").convert("RGB"))
        h, w = img.shape[:2]
        sx, sy = w / int(view["width"]), h / int(view["height"])
        def project_screen(x, y):
            return np.array([x * sx, h - y * sy])
        core = ORANGE if view["kind"] == "tongue" else VIOLET
        segments = []
        for i, seg in enumerate(submitted[label]["segments"].split("|")):
            x1, y1, x2, y2 = map(float, seg.split(","))
            n = (45 if i < 2 else 9) if core == ORANGE else 4
            segments.append(sample_line(img, project_screen(x1, y1), project_screen(x2, y2), core, n))
        total = {key: sum(segment[key] for segment in segments) for key in segments[0]}
        rows.append({"label": label, "offset": int(view["offset"]), **total, "per_segment": segments})
    empty = {}
    for label in ("whirl_pause", "result", "back"):
        img = np.asarray(Image.open(next(CAPTURES.glob(f"*_p1_{label}.png"))).convert("RGB"))
        empty[label] = {name: int(np.all(img == rgb, axis=2).sum()) for name, rgb in
                        (("orange", ORANGE), ("violet", VIOLET))}
    dest = HERE / "色芯与深描边.json"
    dest.write_text(json.dumps({"samples": rows, "whole_frame_exact_color": empty},
                               ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print([(r["label"], r["sections"], r["exact_core"], r["core_with_dark_border"]) for r in rows])
    print(empty)


if __name__ == "__main__":
    main()
