"""Cross-reference target-only working-set additions with unchanged-address VM scan cohorts."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import json
from pathlib import Path

def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def masks(snap):
    result={}
    for token,ranges in snap["private_commit_ranges"].items():
        runs=snap["private_allocations"][token]
        capacity=runs["committed_B"]+runs["reserved_uncommitted_B"]
        mask=0
        for off,size in ranges:
            assert off%4096==size%4096==0 and off+size<=capacity
            mask |= ((1<<(size//4096))-1)<<(off//4096)
        assert mask.bit_count()*4096==runs["committed_B"]
        result[token]=(capacity,mask)
    return result

def sum_pages(group):
    return sum(bits.bit_count() for bits in group.values())

def analyze(room,raw):
    folder=room/"performance"
    observe=read(raw)
    base,end,camp=[read(folder/f"natural-regions-{stage}.json") for stage in ("field_start","field_end","returned_camp")]
    for snap in (base,end,camp):
        assert (snap["run"],snap["pid"],snap["creation_filetime"])==tuple(observe[k] for k in ("run","pid","creation_filetime"))
    lower=base["scan_end_qpc_s"];upper=end["scan_start_qpc_s"]
    previous,now,returned=map(masks,(base,end,camp))
    result=[]
    for cap in (1048576,16580608,33554432):
        gain={}
        for token,(capacity,mask) in now.items():
            prior=previous.get(token,(capacity,0))
            if capacity==cap and prior[0]==cap:
                gain[token]=mask & ~prior[1]
        visible={t:v & returned.get(t,(cap,0))[1] for t,v in gain.items() if returned.get(t,(cap,0))[0]==cap}
        matched=defaultdict(int)
        at_camp=defaultdict(int)
        sites=defaultdict(lambda:defaultdict(int))
        modules=defaultdict(lambda:defaultdict(int))
        site_counts=Counter()
        observed_anywhere=Counter()
        total=overlap=0
        for start,finish,events in observe["batches"]:
            if start<lower or finish>upper:
                continue
            for token,page,tid,pc,n in events:
                if token not in gain:
                    continue
                total+=n
                observed_anywhere[pc]+=n
                bit=1<<page
                if gain[token]&bit:
                    matched[token] |= bit
                    overlap+=n
                    sites[pc][token] |= bit
                    modules[pc.split("+",1)[0]][token] |= bit
                    site_counts[pc]+=n
                    if visible.get(token,0)&bit:
                        at_camp[token] |= bit
        result.append(dict(capacity_B=cap,net_new_addresses_pages=sum_pages(gain),
                           new_still_committed_at_camp_pages=sum_pages(visible),
                           warm_records=total,warm_records_on_new_pages=overlap,
                           distinct_new_pages_with_touch=sum_pages(matched),
                           distinct_new_pages_at_camp_with_touch=sum_pages(at_camp),
                           modules_on_new_pages={mod:dict(distinct_pages=sum_pages(tokens),
                               still_at_camp=sum((mask & visible.get(t,0)).bit_count() for t,mask in tokens.items()))
                               for mod,tokens in modules.items()},
                           sites_on_new_pages=[dict(pc=pc,records=n,distinct_new_pages=sum_pages(sites[pc]),
                               distinct_new_pages_still_at_camp=sum((mask&visible.get(t,0)).bit_count() for t,mask in sites[pc].items()))
                               for pc,n in site_counts.most_common()],
                           sites_on_all_pages=observed_anywhere.most_common()))
    return dict(run=observe["run"],pid=observe["pid"],game_hash=observe["exe_sha256"],
                page_size_B=4096,strict_scan_window_qpc=[lower,upper],
                watcher_qpc=[observe["begin"],observe["end"]],extra_observer_max_query_ms=observe["max_query_ms"],
                records_observed=observe["totals"],groups=result,
                interpretation="An instruction added a page to the working set during the bracketed read interval. This does not identify the allocator that reserved or committed it. Per-site page sets may overlap.")

if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("room",type=Path)
    cli.add_argument("observations",type=Path)
    cli.add_argument("output",type=Path)
    args=cli.parse_args()
    row=analyze(args.room,args.observations)
    args.output.write_text(json.dumps(row,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    for group in row["groups"]:
        print(group["capacity_B"],group["distinct_new_pages_with_touch"],group["sites_on_new_pages"][:4])
