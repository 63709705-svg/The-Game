"""Match the first expedition's four offers and accepted choices in the one-round route and soak rooms."""
import argparse
import json
from pathlib import Path
import re


HERE = Path(__file__).resolve().parent
LOGS = HERE.parents[2] / 'maps/EntryMap/script/.log'
ROOMS = {'short': 'f87d283c13de4213a217fa5ba5a1c013', 'A': '3b52209b5ba14908a16045a3e3a48679',
         'B': 'd12f68594c18411ab9b80841ee80a5d7', 'C': '5707854b1277437ea52c8f065cac29ec'}


def room_brief(room):
    base = LOGS / room
    launch = json.loads((base / 'supervised_gameplay_launch.json').read_text('utf8'))
    rows = {'r1.level7': {}, 'r1.level12': {}}
    with (base / 'lua_player01_test_account1.log').open('rb') as stream:
        for line in stream:
            if b'event=CHOICE_OFFER batch=r1.level13 ' in line:
                break
            if b'event=CHOICE_OFFER ' not in line and b'event=CHOICE_APPLIED ' not in line:
                continue
            fields = dict(x.split('=', 1) for x in line.decode('utf8').split() if '=' in x)
            group = rows.get(fields['batch'])
            if group is None:
                continue
            assert fields['run'] == room
            seat = fields['player']
            if fields['event'] == 'CHOICE_OFFER':
                assert seat not in group
                group[seat] = dict(tick=int(fields['tick']), options=fields['options'].split(','))
            else:
                assert 'selected' not in group[seat] and fields['origin'] == 'ui'
                group[seat]['selected'] = fields['option']
    for group in rows.values():
        assert sorted(group) == list('1234') and all(row['selected'] in row['options'] for row in group.values())
    return {'room': room, 'options': launch['gameplay_options'], 'seats': rows}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--trial', help='ID of the new four-seat native room')
    trial = ap.parse_args().trial
    rooms = dict(ROOMS)
    if trial:
        assert re.fullmatch('[0-9a-f]{32}', trial)
        rooms['trial'] = trial
    report = {label: room_brief(room) for label, room in rooms.items()}
    focus = report['C']['seats']
    for item in report.values():
        item['all_offers_match_C'] = all(row['options'] == focus[level][seat]['options'] for level, group in item['seats'].items()
                                          for seat, row in group.items())
        item['all_selections_match_C'] = all(row['selected'] == focus[level][seat]['selected'] for level, group in item['seats'].items()
                                              for seat, row in group.items())
    assert report['short']['all_offers_match_C'] and report['short']['all_selections_match_C']
    print([(label, data['all_offers_match_C'], data['all_selections_match_C'], [group['1']['tick'] for group in data['seats'].values()])
           for label, data in report.items()])
    filename = f'四人短房七级十二级_{trial}.json' if trial else '首局四席七级十二级短房对照.json'
    (HERE / filename).write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', 'utf8')


if __name__ == '__main__':
    main()
