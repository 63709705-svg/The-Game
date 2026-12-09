"""Measure four-connected near-black regions directly on paired full-resolution RGB PNGs."""

import json
import hashlib
from pathlib import Path

import numpy as np
from PIL import Image


BEFORE = 'd40660ce81f04f45a95c0991ac9c5d57'
AFTER = 'c44216a513254285a735fea1522e0afd'
PHASES = ('camp_same', 'camp_mixed', 'camp_swapped', 'starter_cards', 'moving', 'revived_p1', 'revived_p2')
LIMIT, MINIMUM = 5, 1000


def regions(mask):
    """Label horizontal runs. Neighbouring rows join only where their x intervals overlap."""
    groups, segments, previous = [], [], []

    def root(label):
        while groups[label] != label:
            groups[label] = groups[groups[label]]
            label = groups[label]
        return label

    for y, row in enumerate(mask):
        breaks = np.flatnonzero(np.diff(row, prepend=False, append=False))
        current = []
        first = 0
        for left, right in breaks.reshape(-1, 2).tolist():
            while first < len(previous) and previous[first][1] <= left:
                first += 1
            label = len(groups)
            groups.append(label)
            for other in range(first, len(previous)):
                start, _, parent = previous[other]
                if start >= right:
                    break
                groups[root(parent)] = label
            current.append((left, right, label))
            segments.append((y, left, right, label))
        previous = current

    components = {}
    for y, left, right, label in segments:
        key = root(label)
        c = components.setdefault(key, dict(pixels=0, x0=left, x1=right, y0=y, y1=y+1))
        c.update(pixels=c['pixels'] + right - left, x0=min(c['x0'], left), x1=max(c['x1'], right),
                 y0=min(c['y0'], y), y1=max(c['y1'], y+1))
    selected = [c for c in components.values() if c['pixels'] >= MINIMUM]
    large = np.zeros_like(mask)
    for y, left, right, label in segments:
        if components[root(label)]['pixels'] >= MINIMUM:
            large[y, left:right] = True
    return sorted(selected, key=lambda c: -c['pixels']), large


def measure(archive, room, seat, phase, hashes):
    relative = f'原图/duoroles_{room}_p{seat}_{phase}.png'
    path = archive / room / relative
    assert hashlib.sha256(path.read_bytes()).hexdigest() == hashes[relative]['sha256']
    with Image.open(path) as source:
        assert source.size == (1280, 720) and source.format == 'PNG'
        rgb = np.asarray(source.convert('RGB'))
    mask = np.max(rgb, axis=2) <= LIMIT
    components, large = regions(mask)
    return rgb, mask, large, {'original': str(Path('双席实机') / room / relative).replace('\\', '/'),
                              'near_black_pixels': int(mask.sum()), 'large_components': components,
                              'large_component_pixels': int(large.sum())}


def main():
    base = Path(__file__).resolve().parent
    archive = base / '双席实机'
    hashes = {room: json.loads((archive/room/'原件复核.json').read_text(encoding='utf-8-sig'))
              ['sha256_matched_originals'] for room in (BEFORE, AFTER)}
    rows = []
    crop_box = (390, 225, 825, 425)
    cw, ch = crop_box[2] - crop_box[0], crop_box[3] - crop_box[1]
    comparison = Image.new('RGB', (2*cw+4, 2*ch+4), 'white')
    for seat in (1, 2):
        for phase in PHASES:
            old_rgb, _, old_large, old = measure(archive, BEFORE, seat, phase, hashes[BEFORE])
            rgb, mask, _, new = measure(archive, AFTER, seat, phase, hashes[AFTER])
            footprint = {'pixels': int(old_large.sum()), 'still_near_black': int((old_large & mask).sum())}
            if old_large.any():
                footprint['median_rgb_before'] = np.median(old_rgb[old_large], axis=0).tolist()
                footprint['median_rgb_after'] = np.median(rgb[old_large], axis=0).tolist()
            if phase == 'moving':
                for col, pixels in enumerate((old_rgb, rgb)):
                    comparison.paste(Image.fromarray(pixels).crop(crop_box), (col*(cw+4), (seat-1)*(ch+4)))
            rows.append(dict(seat=seat, phase=phase, before=old, after=new, same_pixel_positions=footprint))
            print(seat, phase, old['large_component_pixels'], '->', new['large_component_pixels'],
                  'remaining same positions', footprint['still_near_black'])
    result = {'before': BEFORE, 'after': AFTER, 'dimensions': [1280, 720], 'max_rgb': LIMIT,
              'min_component_pixels': MINIMUM, 'connectivity': 4, 'bbox_convention': 'right and bottom exclusive',
              'rows': rows}
    (base/'原材质双端像素复核.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n',
                                         encoding='utf-8')
    comparison.save(base/'移动施法同坐标裁切.png')


if __name__ == '__main__':
    main()
