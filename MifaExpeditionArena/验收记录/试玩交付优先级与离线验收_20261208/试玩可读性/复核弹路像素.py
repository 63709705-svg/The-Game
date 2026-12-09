"""Measure the native first-phase P1 inner-edge screenshots from the same BossEdges setup."""
import argparse
import json
from itertools import groupby
from pathlib import Path

from PIL import Image


def matches(pixel, color, tolerance):
    return max(abs(a - b) for a, b in zip(pixel, color)) <= tolerance


def centers(image, fraction):
    y = round(image.height * fraction)
    orange = [x for x in range(round(image.width * .18), round(image.width * .82))
              if matches(image.getpixel((x, y)), (255, 158, 44), 10)]
    runs = [[v for _, v in part] for _, part in groupby(enumerate(orange), lambda p: p[1] - p[0])]
    assert len(runs) == 9, f"Expected nine orange ground strokes in reference row {y}: {runs}"
    return [(r[0] + r[-1]) / 2 for r in runs]


def anchor(image):
    rows = []
    for band in ((.66, .65, .67, .64, .68), (.80, .78, .82, .79, .81)):
        for fraction in band:
            try:
                positions = centers(image, fraction)
            except AssertionError:
                continue
            rows.append((round(fraction * image.height), positions))
            break
    if len(rows) != 2:
        return None
    (y0, a), (y1, b) = rows
    # Intersection of the two outer lanes' centre strokes, not the dragon's animated sprite.
    gap0, gap1 = a[7] - a[1], b[7] - b[1]
    apex_y = y0 - gap0 * (y1 - y0) / (gap1 - gap0)
    return y0, a, y1, b, apex_y


def measure(image, reference):
    original = anchor(reference)
    assert original
    local = anchor(image)
    y0, lower, y1, upper, apex_y = local or original
    observations = []
    for scene, rows, lines in [('wing', (.39, .41, .43, .45, .47), (6, 7, 8)),
                               ('wing_highlight', (320/reference.height, 326/reference.height, 335/reference.height), (8,)),
                               ('ground', (.68, .72, .76, .80), range(9))]:
        for fraction in rows:
            scale = image.height / reference.height
            y = round(apex_y + (reference.height * fraction - original[4]) * scale) if local else round(image.height * fraction)
            for i in lines:
                # In a partial first frame the missing strokes cannot anchor a camera fit.
                reference_y = y if local else reference.height * fraction
                t = (reference_y - y0) / (y1 - y0)
                prediction = lower[i] + (upper[i] - lower[i]) * t
                x = round(prediction if local else image.width/2 + (prediction - reference.width/2)*scale)
                samples = [(pos, image.getpixel((pos, y))) for pos in range(x - 5, x + 6)]
                core = [pos for pos, rgb in samples if matches(rgb, (255, 158, 44), 10)]
                backing = [pos for pos, rgb in samples if matches(rgb, (42, 29, 38), 8)]
                adjacent = any(abs(c - b) <= 3 for c in core for b in backing)
                observations.append(dict(scene=scene, line=i + 1, y=y, x=x, background_rgb=image.getpixel((x+6, y)),
                                         orange_pixels=core, dark_pixels=backing, adjacent=adjacent))
    counts = {}
    for scene in ('wing', 'wing_highlight', 'ground'):
        rows = [r for r in observations if r['scene'] == scene]
        counts[scene] = dict(total=len(rows), orange=sum(bool(r['orange_pixels']) for r in rows),
                             dark_next_to_orange=sum(r['adjacent'] for r in rows))
    return dict(size=list(image.size), anchor='two local nine-stroke ground rows' if local else 'fixed first-frame reference',
                fitted_apex_y=apex_y if local else None, counts=counts, observations=observations)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path)
    parser.add_argument('screenshots', nargs='+', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    with Image.open(args.reference) as src:
        reference = src.convert('RGB')
    result = {}
    for path in [args.reference, *args.screenshots]:
        with Image.open(path) as src:
            result[path.name] = measure(src.convert('RGB'), reference)
        print(path.name, result[path.name]['counts'])
    if args.output:
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
