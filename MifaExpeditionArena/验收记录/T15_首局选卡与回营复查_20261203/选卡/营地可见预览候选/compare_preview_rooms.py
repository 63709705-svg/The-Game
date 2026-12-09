"""Compare same-seat exposure after each fresh four-client room closes; read only precomputed receipts."""
import argparse
import json
from pathlib import Path


def read(p):
    return json.loads(p.read_text(encoding='utf8'))


def diagnostics(seat):
    def counts(phase):
        return {k:seat['reserve_commit_counts'].get(f'{phase}/{k}MiB',0) for k in (4,8)}
    return dict(whole_slow=len(seat['whole']['slow']),whole_max_ms=seat['whole']['max_ms'],
                by_phase={k:dict(slow=len(v['slow']),max_ms=v['max_ms']) for k,v in seat['phases'].items()},
                vmem_by_phase={k:counts(k) for k in ('camp','selectable','other_round')},
                camp_source_begins_after_first_marker=seat['earliest_log_before_full_trace'],
                armed_before_first_fill=seat['armed_before_first_fill'],window_state=seat['window_state'])


def identity(s):
    return [(r['slot'],r['option'],r['labels'],r['icon'],r['glyph'],r['font_sizes'],r['glyph_font'])
            for r in s['stages'] if r['stage']=='contents']


def compare(odd,even,baseline):
    assert odd['arm']=='odd' and even['arm']=='even' and baseline['arm']=='none'
    assert len({x['room'] for x in (odd,even,baseline)})==3
    assert not any(x['capture_requested'] for x in (odd,even,baseline))
    out={}
    for seat in '1234':
        s=odd['seats'][seat] if int(seat)%2 else even['seats'][seat]
        h=even['seats'][seat] if int(seat)%2 else odd['seats'][seat]
        no=baseline['seats'][seat]
        assert not any(x['screenshots'] for x in (s,h))
        ids=identity(s)==identity(h)
        matched=ids and s['first_offer']['options']==h['first_offer']['options']==no['first_offer']['options']
        click=s['first_accepted']==h['first_accepted']==no['first_accepted']
        eligible=bool(s['complete_exposure'] and s['complete_sequence'] and h['complete_sequence'] and not h['complete_exposure']
            and s['armed_before_first_fill'] and h['armed_before_first_fill'] and matched and click)
        def sig(r):
            return r['batch'],r['reward'],r['mode'],tuple(r['options']),r['selected']
        a,b={sig(v) for v in s['actual_selectable']},{sig(v) for v in h['actual_selectable']}
        out[seat]=dict(valid_three_card_exposure=eligible,identical_real_labels=ids,identical_first_real_order=matched,
            same_native_submission=click,identical_menu_signatures=len(a&b),shown_menu_count=len(a),hidden_menu_count=len(b),
            shown=diagnostics(s),hidden=diagnostics(h),no_preview=diagnostics(no))
    return dict(odd=odd['room'],even=even['room'],baseline=baseline['room'],seats=out)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ('odd','even','baseline','output'):
        ap.add_argument(k,type=Path)
    args=ap.parse_args()
    result=compare(read(args.odd),read(args.even),read(args.baseline))
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print({s:d['valid_three_card_exposure'] for s,d in result['seats'].items()})
