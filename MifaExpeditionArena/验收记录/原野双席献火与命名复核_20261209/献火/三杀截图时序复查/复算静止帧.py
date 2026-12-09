"""Recompute the projected ring from both clients' unaltered PNGs and verify archived files."""
from pathlib import Path
import hashlib
import json
import math
import runpy

HERE = Path(__file__).resolve().parent
SAMPLE = runpy.run_path(str(HERE.parents[2] / '原野双席花卫与献火_20261209' / '献火' / '复核圈边像素.py'))
MAIN = HERE.parent / 'b1ca1db36c584b0d869acccd31986528'
HOLD = HERE / '78dd22070f07410bb93025c922bfb628'


def check_files(room):
    result = json.loads((room / 'firerite_results.json').read_bytes())
    for filename, recorded in result['sha256'].items():
        assert hashlib.sha256((room / filename).read_bytes()).hexdigest() == recorded, filename
    return result


def frame(seat, stage, projection):
    image = SAMPLE['capture'](HOLD, stage, seat)
    stats = SAMPLE['sample_edges'](image, projection)
    vw, vh = projection['viewport']
    cx, cy = projection['center']
    x, y = round(cx * image.width / vw), round((vh - cy) * image.height / vh)
    # The fire sprite extends upwards from its green projected ground cross.
    # Report the nearby orange pixels separately from the edge samples.
    near = []
    for py in range(y - 17, y + 9):
        for px in range(x - 11, x + 12):
            red, green, blue = image.getpixel((px, py))
            if red >= 193 and red - green >= 49 and green - blue >= 24:
                near.append((px, py))
    assert near, 'check the flame position manually'
    nearest = min(math.hypot(px - x, py - y) for px, py in near)
    return {
        '原图': [image.width, image.height],
        '投影圈心原图坐标_左上原点': [x, y],
        '圈心附近火色像素数': len(near),
        '最近火色像素距圈心_px': round(nearest, 2),
        '边线抽样': stats,
    }


def main():
    main_log, hold = (check_files(room) for room in (MAIN, HOLD))
    output = {'文件SHA256逐项一致': {MAIN.name: len(main_log['sha256']), HOLD.name: len(hold['sha256'])}, '双席静止帧': {}}
    for entry in hold['seats']:
        seat = entry['seat']
        views = entry['projected_ring']
        a = views['three_hud']
        b = views['three_hold_hud']
        assert a['viewport'] == b['viewport']
        shift = max(math.dist(left, right) for left, right in zip(a['vertices'], b['vertices']))
        output['双席静止帧']['P' + str(seat)] = {
            'A至B最大投影顶点移动_设计像素': round(shift, 6),
            'A': frame(seat, 'three', a),
            'B': frame(seat, 'three_hold', b),
        }
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()

