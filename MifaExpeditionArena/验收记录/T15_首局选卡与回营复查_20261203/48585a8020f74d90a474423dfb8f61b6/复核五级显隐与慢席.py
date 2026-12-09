"""Compare P1's exported visibility calls and P3's own independent physical frame."""
import json
from pathlib import Path
import sys

ROOM = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOM.parent / '选卡/营地可见预览候选'))
from tracy_calls import select


def read(name):
    return json.loads((ROOM / name).read_text(encoding='utf-8-sig'))


def inspect():
    target = read('目标选卡与官方回读.json')
    markers = {x['action']: x['official_zone'] for x in target['saved_native_card_markers']['records']}
    left = markers['mode_begin']['export_start_ns']
    right = markers['mode_end']['export_start_ns']
    trace = ROOM / 'P1真实目标短窗/p1.tracy'
    layers = {}
    for source, name in [(r'y3\object\scene_object\ui.lua', 'set_visible'), ('=[C]', 'set_ui_comp_visible')]:
        layers[name] = [(s, d) for s, d in select(trace, name, source) if left <= s <= s+d <= right]
    assert len(layers['set_visible']) == len(layers['set_ui_comp_visible']) == 38
    for (start, duration), (native_start, native_duration) in zip(*layers.values()):
        assert start <= native_start <= native_start+native_duration <= start+duration
    n = read('实卡与原生帧.json')
    menu = next(w for w in n['windows'] if str(w['seat']) == '3' and w['batch'] == 'r1.level5')
    frame, = [n['unique_frames'][key] for key in menu['long_frame_ids'] if n['unique_frames'][key]['ms'] > 150]
    observations = []
    for sample in menu['samples']:
        if not frame['start'] < sample['capture']['start'] < sample['capture']['end'] < frame['end']:
            continue
        worker, = [x for x in sample['capture']['threads'] if x.get('texture_clear')]
        presenter, = [x for x in sample['capture']['threads'] if x['tid'] == frame['tid_start']]
        observations.append({'sample_qpc': sample['requested'], 'worker_tid': worker['tid'],
                             'clear': worker['texture_clear'], 'presenter_tid': presenter['tid'],
                             'presenter_first_leaf': presenter['first_leaf'], 'presenter_second_leaf': presenter['second_leaf'],
                             'presenter_cpu_between_contexts_ms': presenter['cpu_between_contexts_ms']})
    assert observations
    capture = read('P1真实目标短窗/采集回执.json')
    result = {'room': ROOM.name, 'profiled_seat': 1, 'input': target['actual_choices']['1'],
              'handshake_before_visible_ms': (target['actual_choices']['1']['own_range'][0] - capture['protocol_confirmed_qpc'])*1000,
              'p1_mode_qpc_ns': [markers['mode_begin']['qpc_start_ns'], markers['mode_end']['qpc_start_ns']],
              'p1_visibility_calls': layers, 'p1_native_visibility_total_ms': sum(d for _, d in layers['set_ui_comp_visible'])/1e6,
              'p3_long_frame': {'start_qpc': frame['start'], 'end_qpc': frame['end'], 'ms': frame['ms'],
                                'ms_after_visible': (frame['start']-menu['visible'])*1000,
                                'other_seats_presents': frame['peers'], 'samples': observations}}
    (ROOM / '五级显隐与慢席原生对应.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
    print(result['p1_native_visibility_total_ms'], result['handshake_before_visible_ms'], len(observations))


if __name__ == '__main__':
    inspect()
