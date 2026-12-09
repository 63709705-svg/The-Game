"""Compare the first real decoration render with the four-seat screenshot and WGC captures."""
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image


root = Path(__file__).resolve().parent


def amber(rgb):
    # Broad enough for the baseline mesh's observed PBR lighting and antialiasing.
    r, g, b = np.moveaxis(rgb, -1, 0)
    return (r > 180) & (g > 90) & (g < 195) & (b < 80)


def image_rgb(path):
    with Image.open(path) as picture:
        return np.asarray(picture.convert("RGB"))


baseline = image_rgb(next((root / "装饰物方向校准").glob("*.png")))[170:320, :490]
seats = []
for seat in range(1, 5):
    directory = root / "整扇方向实测"
    log = next(directory.glob(f"lua_player{seat:02}_*.log")).read_text(encoding="utf-8-sig")
    natives = re.findall(r"event=BOSS_FAN_WORLD group=(\d+).*? native=(\d+)", log)
    frame_dir = root / "世界网格窗口首拍" / f"P{seat}"
    meta = json.loads((frame_dir / "窗口首见.json").read_text(encoding="utf-8"))
    with np.load(frame_dir / "窗口石地原像素.npz") as data:
        strips = data["strips"]
        counts = amber(strips).sum(axis=(1, 2))
        ms = 1000 * (data["ticks"] / 1e7 - meta["marks"]["danger_mix"])
        wgc = dict(frames=len(ms), after_mark=int((ms >= 0).sum()),
                   first_ms=round(ms[0], 3), last_ms=round(ms[-1], 3),
                   rows=data["rows"].tolist(), width=strips.shape[2],
                   amber_after_mark=int(counts[ms >= 0].sum()), amber_all=int(counts.sum()))
    screens = {}
    for label in ("danger_mix", "fan1_t12", "fan2_t3", "fan2_t17", "wing3_t1"):
        path = next(directory.glob(f"*_p{seat}_{label}.png"), None)
        if path:
            rgb = image_rgb(path)
            screens[label] = int(amber(rgb[rgb.shape[0] // 2:-100, 200:-200]).sum())
    seats.append(dict(seat=seat, native=natives, wgc=wgc, screenshot_ground=screens))

result = dict(baseline_roi_amber=int(amber(baseline).sum()),
              baseline_exact_226_168_42=int(np.all(baseline == [226,168,42], axis=2).sum()),
              rgb_rule="R>180, 90<G<195, B<80", seats=seats)
(root / "世界网格原像素核对.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
