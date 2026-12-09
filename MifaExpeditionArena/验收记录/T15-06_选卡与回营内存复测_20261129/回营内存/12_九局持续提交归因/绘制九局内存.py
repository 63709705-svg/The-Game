"""Plot the nine completed expeditions from the verified phase-by-phase Windows samples."""
import csv
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


HERE = Path(__file__).resolve().parent
RUN = "78593116a33a4f32938fa98090225299"
STAGES = ["野外2分", "野外4分", "野外6分", "野外8分", "结算", "回营"]
TEAL, BLUE, GREY, INK = "#08665C", "#34569E", "#617383", "#182C38"


def main():
    with (HERE / "四组同阶段原始窗.csv").open(encoding="utf-8-sig", newline="") as f:
        data = {(int(r["round"]), r["stage"]): float(r["private_MiB"]) for r in csv.DictReader(f)
                if r["run"] == RUN and r["valid"] == "1" and int(r["samples"]) >= 2}
    assert all((i, phase) in data for i in range(1, 10) for phase in STAGES[-3:])
    assert all((i, phase) in data for i in (6, 9) for phase in STAGES)
    image = Image.new("RGB", (1480, 710), "white")
    draw = ImageDraw.Draw(image)
    font_dir = Path(os.environ["WINDIR"]) / "Fonts"

    def label(x, y, value, size=21, color=INK, bold=False, anchor="lm"):
        face = "msyhbd.ttc" if bold else "msyh.ttc"
        face = ImageFont.truetype(str(font_dir / face), size)
        draw.text((x, y), value, font=face, fill=color, anchor=anchor)

    label(56, 54, "连续九局的进程私有内存", 39, bold=True)
    label(56, 103, "同一游戏进程、固定种子 150628、原速、无截图。各点取同一游戏阶段内系统读数的中位数。", 21, GREY)
    label(58, 174, "逐局读数", 26, bold=True)
    label(58, 212, "私有内存（MiB）", 19, GREY)
    x0, x1, y0, y1 = 119, 798, 260, 526

    def xy(index, value):
        return (x0 + (x1 - x0) * (index - 1) / 8, y1 - (value - 2020) / 80 * (y1 - y0))

    for val in (2020, 2040, 2060, 2080, 2100):
        _, y = xy(1, val)
        draw.line((x0, y, x1, y), fill="#DAE2E6", width=2)
        label(x0 - 10, y, str(val), 18, GREY, anchor="rm")
    for phase, color in zip(STAGES[-3:], ("#9C6338", BLUE, TEAL)):
        pts = [xy(i, data[i, phase]) for i in range(1, 10)]
        draw.line(pts, fill=color, width=4)
        for x, y in pts:
            draw.ellipse((x - 4, y - 4, x + 4, y + 4), fill=color)
    for i in range(1, 10):
        x, _ = xy(i, 2020)
        label(x, y1 + 25, str(i), 18, GREY, anchor="mm")
    label(x1 + 15, y1 + 25, "局", 17, GREY)
    for x, fill, title in [(133, "#9C6338", "野外 8 分钟"), (357, BLUE, "结算界面"), (578, TEAL, "回营静置")]:
        draw.rectangle((x, 593, x + 29, 605), fill=fill)
        label(x + 40, 599, title.replace("结算前后¹", "结算界面"), 18)

    label(875, 174, "第九局比第六局高多少", 26, bold=True)
    phases = ["野外 2 分钟", "野外 4 分钟", "野外 6 分钟", "野外 8 分钟", "结算界面", "回营静置"]
    for j, (phase, title) in enumerate(zip(STAGES, phases)):
        y = 258 + j * 52
        val = data[9, phase] - data[6, phase]
        color = BLUE if phase == "结算" else TEAL if phase == "回营" else "#7093A0"
        label(875, y, title, 19)
        length = 276 * val / 18
        draw.rectangle((1008, y - 9, 1008 + length, y + 9), fill=color)
        label(1020 + length, y, f"+{val:.2f} MiB", 19, color, bold=True)
    draw.line((55, 638, 1420, 638), fill="#DBE3E6", width=2)
    label(58, 672, "结算取点击返回前的窗口。回营后先进行 Lua 回收，再静置 10 秒。图中各窗口都通过游戏阶段核对。", 19, GREY)
    image.save(HERE / "九局实测内存.png")


if __name__ == "__main__":
    main()

