"""Verify genuine renderer files before the isolated account scenario leaves each page."""
from io import BytesIO
import hashlib
import json
import time

from PIL import Image


LABELS = {
    "account": "load_retry prepare tasks insufficient ready first_strength locked_offer result returned unlocked ranking purchase_retry bought",
    "accountread": "reopened next_strength open_offer hunt_selected",
    "accountedges": "read_error migrated before_max saving purchase_error max_rank partial_loss",
}


def catchup_overlay(image):
    # The native "正在追帧中" dialog has two gold edges and a near-black
    # interior. Check the frame, not the variable length of its progress bar.
    rgb = image.convert("RGB")
    width, height = rgb.size
    xs = [round(width * (0.5 + offset / 1280)) for offset in (-80, -60, -40, 0, 40, 60, 80)]
    def gold(x, y):
        r, g, b = rgb.getpixel((x, y))
        return 145 < r < 249 and 4 < r-g < 40 and g-b > 32
    lines = [y for y in range(round(height*.3), round(height*.63))
             if sum(gold(x, y) for x in xs) >= 6]
    for top in lines:
        for bottom in lines:
            if not 53*width/1280 <= bottom-top <= 75*width/1280:
                continue
            y = round(top + (bottom-top)*.22)
            tones = [rgb.getpixel((xs[i], y)) for i in (0, 1, 5, 6)]
            if sum(max(color)<64 and max(color)-min(color)<17 for color in tones) >= 3:
                return True
    return False


def png_details(raw):
    if not raw.startswith(b"\x89PNG\r\n\x1a\n") or not raw.endswith(b"\0\0\0\0IEND\xaeB`\x82"):
        return None
    try:
        with Image.open(BytesIO(raw)) as image:
            if image.format != "PNG":
                return None
            image.verify()
        with Image.open(BytesIO(raw)) as image:
            image.load()
            dimensions = image.size
            overlay = catchup_overlay(image)
    except (OSError, ValueError, SyntaxError):
        return None
    return {"bytes": len(raw), "size": dimensions, "sha256": hashlib.sha256(raw).hexdigest(),
            "catchup_overlay": overlay}


class AccountScreenshots:
    def __init__(self, args, open_evidence, wait_for_evidence):
        self.folder = args.log_dir
        self.run = self.folder.name
        self.pending = {label: args.capture_dir / f"account_{self.run}_{label}.png"
                        for label in LABELS[args.suite].split()}
        self.open = open_evidence
        self.on_error = wait_for_evidence
        self.seen = {}
        self.denied = {}
        self.verified = {}
        if any(self.folder.glob("account_shot_*")) or any(args.capture_dir.glob(f"account_{self.run}_*.png")):
            raise ValueError("Expected new renderer paths for the fresh account room")

    def publish(self, destination, fields):
        temp = destination.with_suffix(".pending")
        temp.write_text(json.dumps(fields, separators=(",", ":")), encoding="ascii")
        temp.replace(destination)

    def poll(self):
        for label, base in tuple(self.pending.items()):
            prefix = f"account_shot_{label}"
            attempt, since = self.seen.get(label, (0, 0))
            if (self.folder / f"{prefix}.{attempt+1}.asked").is_file():
                attempt += 1
                since = time.monotonic()
                self.seen[label] = attempt, since
            if not attempt:
                continue
            path = base if attempt==1 else base.with_stem(f"{base.stem}_attempt{attempt}")
            try:
                with self.open(path) as source:
                    raw = source.read()
                self.denied.pop(path, None)
                details = png_details(raw)
            except OSError as error:
                self.on_error(path, error, self.denied)
                details = None
            info = {"run": self.run, "label": label, "attempt": attempt, "png": path.name}
            if details and not details["catchup_overlay"]:
                self.publish(self.folder / f"{prefix}.verified", {**info, **details})
                self.verified[base] = path
                del self.pending[label]
            elif time.monotonic() - since >= 2.5:
                retry = self.folder / f"{prefix}.{attempt}.retry"
                if not retry.exists():
                    info.update(details or {})
                    info["reason"] = "native_catchup_overlay" if details else "missing_or_incomplete_png"
                    self.publish(retry, info)
