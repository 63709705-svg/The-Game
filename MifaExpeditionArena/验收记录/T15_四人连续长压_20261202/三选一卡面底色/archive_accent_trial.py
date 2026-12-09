"""Compare both seats' registered-texture trial to the accepted compact-label captures from the same project."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare_images as check


BASE_ID = '50a01e93c8804044a3bee92ccc708249'
BASE = check.HERE / f'四文字真机_{BASE_ID}'
LOGS = check.HERE.parents[2] / 'maps/EntryMap/script/.log'
CAPTURES = Path(r'D:\Program Files\y3\games\2.0\game\LocalData\MifaArenaCaptures')


def offers(room):
    data = []
    with (LOGS / room / 'lua_player01_test_account1.log').open('rb') as stream:
        for line in stream:
            if b'event=CHOICE_OFFER ' in line:
                v = dict(kv.split('=', 1) for kv in line.decode('utf8').split() if '=' in kv)
                data.append([v[k] for k in ('batch', 'player', 'kind', 'options')])
    return data


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('room')
    room = ap.parse_args().room
    assert re.fullmatch('[0-9a-f]{32}', room)
    dest = check.HERE / f'已登记三色线实机_{room}'
    dest.mkdir(exist_ok=True)
    baseline_offers = offers(BASE_ID)
    assert baseline_offers and offers(room) == baseline_offers
    (dest / '同卡牌序.json').write_text(json.dumps({'old': BASE_ID, 'new': room, 'offers': baseline_offers}, indent=2) + '\n', 'utf8')
    counts = dict(images=0, texts_exact=0, cards_exact=0, icons_same=0, rims_ok=0, accents_ok=0)
    bars, regions = [], []
    for seat in (1, 2):
        for case in check.CASES:
            suffix = f'_p{seat}_{case}.png'
            reference = BASE / ('cardinal_' + BASE_ID + suffix)
            source = CAPTURES / ('cardinal_' + room + suffix)
            shot = dest / source.name
            shutil.copyfile(source, shot)
            result = check.compare(check.read_image(reference), check.read_image(shot))
            result.update(seat=seat, case=case, original=reference.name, trial=shot.name,
                          original_sha256=hashlib.sha256(reference.read_bytes()).hexdigest(),
                          trial_sha256=hashlib.sha256(shot.read_bytes()).hexdigest())
            regions.append(result)
            counts['images'] += 1
            counts['texts_exact'] += sum(label['same_position_dice'] == 1 for label in result['text'].values())
            counts['icons_same'] += sum(icon['fraction_within_4'] == 1 for icon in result['icons'])
            counts['rims_ok'] += sum(not rim['review'] for rim in result['button_rims'].values())
            for name, pair in result['rectangles'].items():
                old, new = pair['old'], pair['new']
                if not name.startswith('accent_'):
                    counts['cards_exact'] += int(old['visible_box'] == new['visible_box'])
                    continue
                delta = ([b - a for a, b in zip(old['visible_box'], new['visible_box'])]
                         if old['visible_box'] and new['visible_box'] else None)
                bars.append({'seat': seat, 'case': case, 'bar': name, 'color': old['color'], 'old_new_longest_px':
                             [old['longest_contiguous_row_px'], new['longest_contiguous_row_px']],
                             'old_new_pixels': [old['colored_pixels'], new['colored_pixels']], 'edge_deltas': delta, 'review': pair['review']})
                counts['accents_ok'] += int(not pair['review'])
    output = dict(room=room, baseline=BASE_ID, counts=counts, bars=bars, images=regions)
    (dest / '同版六图核查.json').write_text(json.dumps(output, indent=2, ensure_ascii=False) + '\n', 'utf8')
    log = LOGS / room
    for name in ('cardinal_results.json', 'cleanup.json', 'playtest-supervisor.log'):
        if (log / name).exists():
            shutil.copyfile(log / name, dest / name)
    print(json.dumps(counts))
    for bar in bars:
        if bar['seat'] == 1:
            print(bar['case'], bar['bar'], bar['color'], bar['old_new_longest_px'], bar['edge_deltas'], bar['review'])


if __name__ == '__main__':
    main()
