"""Measure seven backgrounds, each card's icon and visible lettering in six native Y3 screenshots."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path

import numpy as np
from PIL import Image


HERE = Path(__file__).resolve().parent
BASE_RUN = '988bf46007514c919ee9e15684d2aa0d'
BASE_CAPTURES = next(HERE.parents[1].glob('T15-06_选卡与回营内存复测*/回营内存/13_*/同值卡面更新复测/成员行与副标题画布专项/双端选卡画面'))
DIMENSIONS = (1280, 720)
CENTERS = (455, 640, 825)
CASES = ('expansion_level_3', 'expansion_imprint', 'expansion_level_5')
INK = (239, 247, 241)
MUTED = (171, 197, 193)


def read_image(path):
    with Image.open(path) as image:
        if image.size != DIMENSIONS:
            raise ValueError(f'{path.name}: expected {DIMENSIONS}, got {image.size}')
        return np.asarray(image.convert('RGB'), dtype=np.int16)


def near(pixels, color, tolerance):
    return np.max(np.abs(pixels - color), axis=-1) <= tolerance


def bounds(mask):
    ys, xs = np.nonzero(mask)
    if len(xs):
        return [int(xs.min()), int(ys.min()), int(xs.max() + 1), int(ys.max() + 1)]
    return None


def extent(hits, offset):
    idx = np.flatnonzero(hits)
    return [int(idx[0] + offset), int(idx[-1] + offset + 1)] if idx.size else None


def rectangle(image, kind, center, color):
    if kind == 'panel':
        xs = np.arange(302, 979)
        ys = np.arange(220, 501)
        rows, cols = [260, 278, 434, 442], [486, 505, 773, 795]
        # The cards cover the middle of the panel. The four rows cross each exposed edge.
        core = image[260:270, 472:492]
    elif kind == 'card':
        xs = np.arange(center - 88, center + 89)
        ys = np.arange(309, 432)
        rows, cols = [330, 349, 374, 400, 408], [center - 70, center - 59, center + 55, center + 70]
        core = image[399:406, center - 69:center - 58]
    else:
        xs = np.arange(center - 90, center + 91)
        ys = np.arange(309, 324)
        region = image[ys[:, None], xs]
        mask = near(region, color, 10)
        bb = bounds(mask)
        if bb:
            bb = [bb[0] + int(xs[0]), bb[1] + int(ys[0]), bb[2] + int(xs[0]), bb[3] + int(ys[0])]
        runs = (sum(1 for _ in group) for row in mask for painted, group in itertools.groupby(row) if painted)
        return {'visible_box': bb, 'colored_pixels': int(mask.sum()), 'color': list(map(int, color)),
                'colored_pixels_per_row': mask.sum(1).astype(int).tolist(),
                'longest_contiguous_row_px': max(runs, default=0)}
    horizontal = extent(near(image[np.array(rows)[:, None], xs], color, 8).sum(0) >= 2, xs[0])
    vertical = extent(near(image[ys[:, None], np.array(cols)], color, 8).sum(1) >= 2, ys[0])
    bb = [horizontal[0], vertical[0], horizontal[1], vertical[1]] if horizontal and vertical else None
    return {'visible_box': bb, 'core_color_median': np.median(core, axis=(0, 1)).astype(int).tolist(),
            'core_matching_fraction': round(float(near(core, color, 8).mean()), 4)}


def compare_text(old, new, roi, color):
    x0, y0, x1, y1 = roi
    # At tolerance 14 the dark plate and bright button edge are outside the reported ink.
    ma = near(old[y0:y1, x0:x1], color, 14)
    mb = near(new[y0:y1, x0:x1], color, 14)
    a, b = int(ma.sum()), int(mb.sum())
    dice = 2 * int((ma & mb).sum()) / (a + b) if a + b else 0
    ba, bb = bounds(ma), bounds(mb)
    return {'roi': list(roi), 'old_new_ink_pixels': [a, b], 'old_new_ink_bounds_relative': [ba, bb],
            'same_position_dice': round(dice, 5), 'review': min(a, b) < 10 or dice < 0.93}


def compare(old, new):
    shapes = {}
    labels = {}
    icons = []
    edges = {}
    shape_inputs = [('panel', 'panel', 640, (13, 29, 36), 603, 243)]
    for i, cx in enumerate(CENTERS, 1):
        bar = np.median(old[315:318, cx - 30:cx - 10], axis=(0, 1)).astype(int)
        shape_inputs.extend([(f'card_{i}', 'card', cx, (31, 56, 63), 166, 112),
                             (f'accent_{i}', 'accent', cx, bar, 163, 3)])
        for label, roi, tint in (
            ('name', (cx - 24, 320, cx + 74, 354), INK), ('note', (cx - 78, 355, cx + 78, 377), MUTED),
            ('preview', (cx - 79, 377, cx + 79, 402), INK), ('action', (cx - 42, 403, cx + 42, 423), bar),
        ):
            labels[f'card_{i}_{label}'] = compare_text(old, new, roi, tint)
        icon_old = old[325:349, cx - 54:cx - 29]
        icon_new = new[325:349, cx - 54:cx - 29]
        icon_diff = np.abs(icon_old - icon_new)
        icons.append({'card': i, 'interior_rgb_mae': round(float(icon_diff.mean()), 3),
                      'fraction_within_4': round(float((icon_diff.max(2) <= 4).mean()), 4)})
        for side, (x0, y0, x1, y1) in {
            'right': (cx + 68, 337, cx + 85, 407), 'bottom': (cx - 62, 417, cx + 63, 428),
        }.items():
            fractions = []
            for image in (old, new):
                pixels = image[y0:y1, x0:x1]
                neutral_light = (pixels.max(2) - pixels.min(2) <= 18) & (pixels.min(2) >= 145)
                fractions.append(round(float(neutral_light.mean()), 4))
            edges[f'card_{i}_{side}_rim'] = {'roi': [x0, y0, x1, y1], 'old_new_bright_fraction': fractions,
                                             'review': fractions[1] < 0.5 * fractions[0]}
    for name, kind, cx, tint, width, height in shape_inputs:
        a, b = rectangle(old, kind, cx, tint), rectangle(new, kind, cx, tint)
        bb = b['visible_box']
        if bb:
            sizes = [bb[2] - bb[0], bb[3] - bb[1]]
            offset = [(bb[2] + bb[0] - 1) / 2 - cx, (bb[3] + bb[1] - 1) / 2 - {'panel': 360, 'card': 370, 'accent': 316}[kind]]
            if kind == 'accent':
                review = not (120 <= sizes[0] <= width + 7 and 1 <= sizes[1] <= height + 3
                              and b['colored_pixels'] >= max(120, 0.70 * a['colored_pixels'])
                              and b['longest_contiguous_row_px'] >= 0.85 * a['longest_contiguous_row_px'])
            else:
                review = (not 0.74 * width <= sizes[0] <= 1.09 * width or not 0.75 * height <= sizes[1] <= 1.12 * height
                          or b['core_matching_fraction'] < 0.75)
            old_box = a['visible_box']
            old_cx = (old_box[0] + old_box[2] - 1) / 2 - cx if old_box else 0
            # The original solid character has an asymmetric soft right edge.
            # Record the shift even when the image now fills its intended geometric center.
            review = review or min(abs(offset[0]), abs(offset[0] - old_cx)) > 22 or abs(offset[1]) > 12
        else:
            sizes, offset, review = None, None, True
        shapes[name] = {'old': a, 'new': b, 'design_pixel_size': [width, height], 'new_color_size': sizes,
                        'new_color_center_offset': offset, 'review': review}
    for name, roi in (('heading', (545, 257, 746, 288)), ('subtitle', (470, 287, 810, 311)), ('members', (418, 439, 862, 467))):
        labels[name] = compare_text(old, new, roi, INK if name == 'heading' else MUTED)
    return {'rectangles': shapes, 'text': labels, 'icons': icons, 'button_rims': edges,
            'review': [k for k, v in (shapes | labels | edges).items() if v['review']] +
                      [f"card_{r['card']}_icon" for r in icons if r['fraction_within_4'] < 0.90]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('captures', type=Path)
    parser.add_argument('run')
    parser.add_argument('output', type=Path)
    parser.add_argument('--baseline-captures', type=Path, default=BASE_CAPTURES)
    parser.add_argument('--baseline-run', default=BASE_RUN)
    args = parser.parse_args()
    results = []
    for seat in (1, 2):
        for case in CASES:
            suffix = f'_p{seat}_{case}.png'
            old = args.baseline_captures / f'cardinal_{args.baseline_run}{suffix}'
            new = args.captures / f'cardinal_{args.run}{suffix}'
            result = compare(read_image(old), read_image(new))
            result.update(seat=seat, case=case, original=old.name, candidate=new.name,
                          original_sha256=hashlib.sha256(old.read_bytes()).hexdigest(),
                          candidate_sha256=hashlib.sha256(new.read_bytes()).hexdigest())
            results.append(result)
    args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2) + '\n', 'utf8')
    print([(v['seat'], v['case'], v['review']) for v in results])


if __name__ == '__main__':
    main()
