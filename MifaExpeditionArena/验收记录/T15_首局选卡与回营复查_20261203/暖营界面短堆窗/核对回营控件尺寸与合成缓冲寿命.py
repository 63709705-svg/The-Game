"""Reconstruct this room's P1 prepare text requests and follow each heap pointer through the short ETL."""
from bisect import bisect_right
from collections import defaultdict, deque, namedtuple
from hashlib import blake2s, sha256
from pathlib import Path
import argparse
import json
import math
import re
import sys

ASSETS = Path(__file__).resolve().parents[3] / 'playtest_assets'
sys.path.insert(0, str(ASSETS))
import heap_etl_report as etw

Event = namedtuple('Event', 'seq q tid op heap addr size prev')
Control = namedtuple('Control', 'name width height')
read = lambda p: json.loads(p.read_text(encoding='utf-8-sig'))


def source_controls(layout):
    text = layout.read_text(encoding='utf-8-sig')
    assert "math.max(42,font*1.7)" in text and "v:set_ui_size(w,h)" in text
    def control(name, width, font):
        return Control(name, width, math.floor(max(42, font * 1.7)))
    def named(key):
        match = re.search(r"label\(root,'" + key + r"','[^']+',-?[\d.]+,-?[\d.]+,(\d+),(\d+),", text)
        return control(key, *map(int, match.groups()))
    def box(name):
        assert "label(parent,nil,group,x,y+h*.30,40,24,rgb)" in text
        return control(name, 40, 24)
    def button(name, width):
        assert "label(b,action,group,x,y,w-4,23," in text
        return [box(name+'_box'), control(name, width-4, 23)]
    density = re.search(r"button\('density','all',-?\d+,-?\d+,(\d+),", text)
    tab = re.search(r"button\(t\[1\],'all',\(i-2\)\*310,152,(\d+),", text)
    start = re.search(r"button\('start','start',-?\d+,-?\d+,(\d+),", text)
    fields = [box('panel'), named('title'), named('wallet'), *button('density', int(density.group(1)))]
    for key in ('prepare', 'research', 'tasks'):
        fields.extend(button(key, int(tab.group(1))))
    fields.extend([box('upper_rule'), box('portrait_tile'), named('figure'), named('heading'),
                   named('first'), named('second'), named('third'), box('lower_rule'), named('status'),
                   *button('start', int(start.group(1)))])
    return fields


def predicted(c, pad):
    return 4 * (c.width + pad) * (c.height + pad) + 23


def stream(perf, meta):
    events = []
    previous = defaultdict(lambda: deque(maxlen=2))
    def collect(event):
        h = event.header
        op = h.descriptor_other[3]
        if h.pid != meta['pid'] or bytes(h.provider) != etw.HEAP or op not in etw.FIELDS:
            return
        data = etw.payload_fields(event, op)
        window = previous[h.tid]
        nested = op == 34 and len(window) == 2 and window[0] == (33, (data[0], data[3], data[1])) and window[1] == (36, (data[0], data[2]))
        window.append((op, data))
        if nested:
            return
        if events and h.qpc < events[-1].q:
            raise ValueError('Non-monotonic PID event stream')
        addr, size, old = 0, 0, 0
        if op in (33, 37, 42):
            _, size, addr = data
        elif op == 36:
            addr = data[1]
        elif op == 34:
            _, addr, old, size, _ = data
        events.append(Event(len(events), h.qpc, h.tid, op, data[0], addr, size, old))
    header = etw.read_etl(perf/'solo-heap.etl', collect)
    assert header['qpc_frequency_hz'] == meta['qpc_frequency_hz'] and header['clock_type'] == 1
    assert not any(header[k] for k in ('header_events_lost', 'header_buffers_lost', 'consumer_events_lost'))
    return events, header


def audit(room, layout):
    perf = room/'performance'
    meta, owner, coverage = (read(perf/n) for n in ('solo-heap.json','seat_processes.json','return-heap-coverage.json'))
    assert meta['run'] == room.name == coverage['run']
    assert meta['pid'] == owner['seats']['1']['pid'] and meta['creation_filetime'] == owner['seats']['1']['process_start_filetime']
    assert meta['seat'] == 1 and meta['status'] == 'stopped' and meta['suite'] == 'party_return_to_camp'
    assert not any(meta[k] for k in ('events_lost','log_buffers_lost','guard_exit_code','stop_result','start_result'))
    version = read(room/'运行版本.json')
    assert 'lua_mifa_boss@4' in version['arguments'] and not any('duo' in v for v in version['arguments'])
    digest = sha256(layout.read_bytes()).hexdigest()
    layout_hash = next((f['sha256'] for f in version['source_files'] if f['path'].endswith('/mifa_meta_view.lua')), None)
    if layout_hash:
        assert digest == layout_hash
    log = (room/'lua_player01_test_account1.log').read_text(encoding='utf-8-sig')
    display = next(l.split('event=PERF_DISPLAY ')[1].split(' run=')[0] for l in log.splitlines() if 'event=PERF_DISPLAY ' in l)
    assert 'get_window_real_x_size=1920 get_window_real_y_size=1080' in display
    fields = source_controls(layout)
    sizes = [predicted(c, 2) for c in fields]
    hz = meta['qpc_frequency_hz']
    anchor = round(coverage['markers']['prepare'] * hz)
    events, header = stream(perf, meta)
    assert events[0].q < anchor < anchor + hz//4 < events[-1].q
    ms = lambda q: round((q-anchor)*1000/hz, 4)
    def detail(ev):
        return dict(qpc=ev.q, after_prepare_ms=ms(ev.q), tid=ev.tid, op=ev.op, bytes=ev.size)
    by_thread, by_ptr, destroyed = defaultdict(list), defaultdict(list), defaultdict(list)
    for ev in events:
        if ev.op == 35:
            destroyed[ev.heap].append(ev.seq)
        if ev.op in (33, 34, 36) and ev.addr:
            by_ptr[ev.heap, ev.addr].append(ev.seq)
        if ev.op == 34 and ev.addr and ev.prev != ev.addr:
            by_ptr[ev.heap, ev.prev].append(ev.seq)
        if ev.op in (33,34) and ev.addr and ev.size >= 7000 and anchor <= ev.q < anchor + hz//4:
            by_thread[ev.tid].append(ev)
    anchors = []
    for tid, rows in by_thread.items():
        for start in range(len(rows)-4):
            if [ev.size for ev in rows[start:start+5]] == sizes[:5]:
                anchors.append((tid, start))
    if len(anchors) != 1:
        raise ValueError(f'Expected one unmodified panel-title-wallet-density signature, observed {anchors}')
    tid, start = anchors[0]
    draws = by_thread[tid]
    bound = next(i for i in range(start+5, len(draws)) if draws[i].size == sizes[-1])
    main = draws[start:bound+1]
    expected_sizes = set(sizes)
    matching = [ev for ev in main if ev.size in expected_sizes]
    exact = [ev.size for ev in matching] == sizes
    def lifetime(ev):
        key = ev.heap, ev.addr
        touches = by_ptr[key]
        later = touches[bisect_right(touches, ev.seq):]
        heap_end = destroyed[ev.heap]
        hd = bisect_right(heap_end, ev.seq)
        if hd < len(heap_end):
            later = sorted([idx for idx in later if idx < heap_end[hd]] + [heap_end[hd]])
        retire = reuse = None
        why = 'trace_end'
        for idx in later:
            v = events[idx]
            allocating = v.op in (33,34) and v.addr == ev.addr
            if retire is None:
                if v.op == 36 and v.addr == ev.addr:
                    retire, why = v, 'HeapFree'
                elif v.op == 34 and v.prev == ev.addr:
                    retire, why = v, 'HeapRealloc'
                elif v.op == 35:
                    retire, why = v, 'HeapDestroy'
                elif allocating:
                    why = 'address_overwritten_without_release'
                    break
            if retire is not None and allocating:
                reuse = v
                break
        token = blake2s((str(ev.heap)+'/'+str(ev.addr)).encode('ascii'), key=bytes.fromhex(room.name), digest_size=12).hexdigest()
        return dict(heap_pointer_token=token, ended_by=why, end=detail(retire) if retire else None,
                    lifetime_ms=round((retire.q-ev.q)*1000/hz,4) if retire else None,
                    first_later_same_heap_and_address=detail(reuse) if reuse else None)
    direct_path = room/'四人第三次回营108KiB扩堆.json'
    direct = read(direct_path)['signed_108KiB_requests'] if direct_path.exists() else []
    direct_by_request = {r['qpc']:(r,x) for x in direct if x.get('exact_heap_matches') == 1 for r in x.get('first_same_heap_requests_within_2ms', [])}
    records = []
    for index, ev in enumerate(matching):
        data = dict(**detail(ev), **lifetime(ev))
        if exact:
            c = fields[index]
            data.update(field=c.name, width=c.width, floor_height=c.height, formula_with_0_1_2_px=[predicted(c,p) for p in range(3)])
        if ev.q in direct_by_request:
            alloc, exp = direct_by_request[ev.q]
            assert exp['tid'] == ev.tid and alloc['requested_B'] == ev.size
            data['signed_expand'] = dict(expand_qpc=exp['heap_qpc'], request_after_expand_us=alloc['delta_us'],
                requested_range_in_new_extent_B=alloc['same_committed_B'], next_camp_same_committed_B=exp['new_then_in_following_camp_B'])
        records.append(data)
    expansions = []
    for ev in events:
        if ev.tid != tid or ev.op != 37 or not (main[0].q <= ev.q <= main[-1].q):
            continue
        req = next((v for v in events[ev.seq+1:] if v.tid == tid and v.heap == ev.heap and v.op in (33,34) and v.addr), None)
        extent_start = (ev.addr + 4095)//4096*4096
        overlap = max(0, min(extent_start+ev.size, req.addr+req.size)-max(extent_start, req.addr)) if req else None
        expansions.append(dict(**detail(ev), first_subsequent_same_thread_heap_request=detail(req) if req else None, request_overlap_with_page_aligned_extent_B=overlap))
    stages = [l.split('event=META_VIEW ')[1].split(' run=')[0] for l in log.splitlines() if 'event=META_VIEW ' in l and 'round=4 ' in l]
    independent_pitch = {}
    if exact:
        by_field = {r['field']:r for r in records}
        for name, a, b, axis in [('fixed_height','second','status','width'),('fixed_width','first','heading','floor_height')]:
            left, right = by_field[a],by_field[b]
            perpendicular = 'floor_height' if axis=='width' else 'width'
            assert left[perpendicular] == right[perpendicular]
            dimension_delta = right[axis] - left[axis]
            byte_delta = right['bytes'] - left['bytes']
            bits, remainder = divmod(byte_delta,4*dimension_delta)
            independent_pitch[name] = dict(from_field=a,to_field=b,dimension_delta=dimension_delta,
                observed_byte_delta=byte_delta,pixels_on_other_axis_from_delta=bits,division_remainder=remainder,
                source_pixels_on_other_axis=left[perpendicular],inferred_total_pad_other_axis=bits-left[perpendicular])
        independent_pitch['fixed_request_overhead_B_by_field'] = {
            r['field']:r['bytes'] - 4*(r['width']+independent_pitch['fixed_width']['inferred_total_pad_other_axis'])*
                (r['floor_height']+independent_pitch['fixed_height']['inferred_total_pad_other_axis']) for r in records}
    return dict(room=room.name, source_snapshot=layout.name, source_sha256=digest, prelaunch_source_sha256=layout_hash,
                p1_pid=meta['pid'], prepare_qpc=anchor, header=header, relative_clock='Windows QPC, ms from P1 round 4 prepare',
                observed_display=display, round4_camp_native_view=stages,
                actual_heap_event_span_ms=[ms(events[0].q),ms(events[-1].q)], observed_PID_events=len(events),
                unmodified_five_request_signature=sizes[:5], unique_signature_threads=[x[0] for x in anchors], render_tid=tid,
                source_ordered_expected_draws=[dict(field=c.name,width=c.width,floor_height=c.height,request_B=predicted(c,2)) for c in fields],
                source_order_exact=exact, matched_allocations=records, independent_axis_check=independent_pitch,
                all_render_thread_7000B_or_larger_in_main=[detail(ev) for ev in main], primary_expansions=expansions,
                primary_extent_audit_present=direct_path.exists(),
                remainder_render_7000B_or_larger_to_250ms=[detail(ev) for ev in draws[bound+1:]])


def report(data, room):
    rows = data['matched_allocations']
    out = ['# P1 第三次回营的合成申请与释放', '',
           f"房号 {room.name}。以 P1 新营 prepare 原生回执为零点。核对的真实窗口为 1920×1080，游戏另报客户区高度 991。在本次进程的各线程分别搜索面板、标题、钱包、密度底色与文字五项原始申请的连续前缀，唯一命中线程 {data['render_tid']}。此后至首个开始按钮标题之间逐笔核算。", '',
           '字段按无角色选择的本房准备页列出。first、second、third 依次为锋研、珠猎任务状态、破除封像条件。status 显示档案及出征状态。文字标识由受测布局、尺寸及顺序推断。ETW 记录实际进程的请求字节和堆地址，没有项目字段名。', '',
           '| 控件 | 宽×取整高 | 宽、高各增 0 / 1 / 2 像素时申请 B | 实际 B | 申请 / 结束 ms | 寿命 ms | 同地址再次申请 ms / B |','|---|---|---|---:|---|---:|---|']
    for r in rows:
        end, reuse = r['end'],r['first_later_same_heap_and_address']
        size = f"{r['width']}×{r['floor_height']}" if 'width' in r else '—'
        predictions = ' / '.join(map(str,r.get('formula_with_0_1_2_px',[])))
        out.append(f"| {r.get('field','未匹配')} | {size} | {predictions} | {r['bytes']} | {r['after_prepare_ms']:.4f} / "
                   f"{end['after_prepare_ms'] if end else '未见'} | {r['lifetime_ms']} | "
                   f"{str(reuse['after_prepare_ms'])+' / '+str(reuse['bytes']) if reuse else '窗内未见'} |")
    free = [r for r in rows if r['ended_by']=='HeapFree']
    if data['independent_axis_check']:
        pitch = data['independent_axis_check']
        high,wide = pitch['fixed_height'],pitch['fixed_width']
        overheads = sorted(set(pitch['fixed_request_overhead_B_by_field'].values()))
        out += ['',f"另用单轴尺寸差分消去固定开销。同高的 second 和 status 宽度相差 {high['dimension_delta']}，请求相差 {high['observed_byte_delta']} B，以 4 字节像素换算得到每列 {high['pixels_on_other_axis_from_delta']} 像素，对应布局高 {high['source_pixels_on_other_axis']}。同宽的 first 和 heading 高度相差 {wide['dimension_delta']}，请求相差 {wide['observed_byte_delta']} B，得到每行宽 {wide['pixels_on_other_axis_from_delta']} 像素，对应布局宽 {wide['source_pixels_on_other_axis']}。分别解出宽、高的增量后，各字段实测字节扣去像素负载的剩余值为 {'、'.join(map(str,overheads))} B。"]
    out += ['',f"尺寸对照取四字节像素，依次计算 4×(宽+p)×(取整高+p)+23，p 分别取 0、1、2。主序列与布局顺序{'逐项相符' if data['source_order_exact'] else '有差异'}。同一线程及主序列还有 {len(data['all_render_thread_7000B_or_larger_in_main'])-len(rows)} 笔至少 7000 B 的其他申请，JSON 将其随主序列完整保留。", '',
            f"{len(rows)} 笔匹配申请中，{len(free)} 笔可逐一追到同一堆、同一地址的 HeapFree。采样窗相对新营从 {data['actual_heap_event_span_ms'][0]} 至 {data['actual_heap_event_span_ms'][1]} ms。后续复用列只取跟踪时段内的首次实际重用。", '']
    for r in rows:
        if 'signed_expand' in r:
            ex = r['signed_expand']
            out.append(f"- {r.get('field','未匹配')} 申请 {r['bytes']} B，紧随同一堆的 108 KiB 扩堆 {ex['request_after_expand_us']:.1f} µs。它与新页范围的实际交叠为 {ex['requested_range_in_new_extent_B']} B。此轮扩堆至下一营仍提交 {ex['next_camp_same_committed_B']} B，原申请已于 +{r['end']['after_prepare_ms'] if r['end'] else '未见'} ms 结束。")
    source_attested = '开房前清单记录的布局指纹与所用副本相符。' if data['prelaunch_source_sha256'] else '本房开房前清单未单列布局文件，所用旧布局封存副本与原生尺寸和顺序交叉核对。'
    out += ['', '所有尺寸仅在上述分辨率和受测布局核实。'+source_attested+'扩堆保留的页与堆分配的寿命分开计量。后续同尺寸请求在逐笔文件另列。', '',
            '[逐笔申请、分配寿命和后续重绘](回营控件申请顺序与寿命.json) · [Windows 原始 ETL](performance/solo-heap.etl) · [原生营地时标](performance/return-heap-coverage.json) · [堆采样回执](performance/solo-heap.json) · [原生进程日志](lua_player01_test_account1.log)', '',
            f"[受测布局](../暖营界面短堆窗/{data['source_snapshot']}) · [复算程序](../暖营界面短堆窗/核对回营控件尺寸与合成缓冲寿命.py)"]
    return '\n'.join(out)+'\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('room', type=Path)
    parser.add_argument('layout', type=Path)
    args = parser.parse_args()
    result = audit(args.room,args.layout)
    (args.room/'回营控件申请顺序与寿命.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (args.room/'回营控件申请顺序与寿命.md').write_text(report(result,args.room),encoding='utf-8')
    print('Source order exact:',result['source_order_exact'],'Matches:',len(result['matched_allocations']))
