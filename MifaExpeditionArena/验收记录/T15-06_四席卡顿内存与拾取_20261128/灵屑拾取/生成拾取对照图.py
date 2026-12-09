"""Compare matched native frames at the same scale. White rings identify a visible shard."""
from math import dist
from pathlib import Path
import re

from PIL import Image, ImageDraw, ImageFont


here = Path(__file__).resolve().parent
old = here.parents[1] / "怪潮与灵屑体验对标_20261128/T05灵屑实测"
fonts = Path("C:/Windows/Fonts")
title = ImageFont.truetype(str(fonts / "msyhbd.ttc"), 30)
label = ImageFont.truetype(str(fonts / "msyhbd.ttc"), 22)
body = ImageFont.truetype(str(fonts / "msyh.ttc"), 17)
muted = "#acbecb"


def frames(path, event):
    rows = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if f"event={event} " in line:
            row = dict(re.findall(r"(\w+)=([^\s]+)", line.split("[MIFA]", 1)[1]))
            rows[row["stage"]] = row
    return rows


def compare(name, note, cases, stages, labels, output):
    sheet = Image.new("RGB", (1252, 858), "#14212a")
    draw = ImageDraw.Draw(sheet)
    draw.text((26, 15), name, font=title, fill="white")
    draw.text((26, 60), note, font=body, fill=muted)
    for row_index, (caption, records, photo) in enumerate(cases):
        top = 103 + row_index * 375
        draw.text((26, top), caption, font=label, fill="#9eeddb")
        for index, (key, heading) in enumerate(zip(stages, labels)):
            row = records[key]
            with Image.open(photo(row)) as source:
                image = source.convert("RGB")
            # Preserve native pixels. Export heights differ with the renderer's aspect ratio.
            assert image.width == 1280 and image.height >= 600, image.size
            if row["visible"] == "1":
                x = round(float(row["screen_x"]) * image.width / float(row["width"]))
                y = round((1 - float(row["screen_y"]) / float(row["height"])) * image.height)
                ImageDraw.Draw(image).ellipse((x-14, y-14, x+14, y+14), outline="white", width=2)
            left = 26 + index * 403
            y0 = image.height // 2 - 169
            sheet.paste(image.crop((444, y0, 836, y0 + 269)), (left, top + 37))
            origin = tuple(float(row[k]) for k in ("x", "y"))
            target = tuple(float(row[k]) for k in ("target_x", "target_y"))
            draw.text((left, top+315), f"{heading}   {dist(origin,target):.2f} cm", font=body, fill="white")
            draw.text((left, top+340), f"战斗帧 {row['tick']}    队伍累计经验 {row['total']}", font=body, fill=muted)
    sheet.save(output, quality=93, subsampling=0)


solo = []
for caption, directory in (("旧版 160 cm", old / "03_单人原速拾取"), ("新版 240 cm", here / "240cm_单人原速")):
    rows = frames(directory / "单人原始引擎.log", "SHARDSOLO_FRAME")
    solo.append((caption, rows, lambda r, d=directory: d / "引擎逐拍原图" / r["file"]))
compare("移动角色接住普通灵屑", "EN_001 · 同一入口和镜头 · 引擎逐拍原图局部，白圈标出灵屑；各行飞行均为 6 个战斗帧。", solo,
        ("f00", "f03", "f06"), ("锁定", "中途", "抵达"), here / "单人移动拾取前后对照.jpg")

pair = []
for caption, directory in (("旧版 160 cm · 双人在 210 cm 停留后，移至 150 cm 才锁定", old / "02_双端完整截图"),
                           ("新版 240 cm · 双人在 241 cm 停留后，移至 210 cm 即锁定", here / "240cm_双端")):
    rows = frames(directory / "lua_player01_test_account1.log", "SHARDPAIR_FRAME")
    pair.append((caption, rows, lambda r, d=directory: d / f"shardpair_{r['run']}_p1_{r['stage']}.png"))
compare("双人争取同一颗灵屑", "均为 P1 视角的原生截图局部。锁定后 P2 走得更近，灵屑继续追随移动中的 P1，两端共享一次入账。", pair,
        ("ground", "flight1", "arrival"), ("地面静止", "向 P1 飞行", "抵达 P1"), here / "双人同距拾取前后对照.jpg")
