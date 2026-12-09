"""Correlate bound P1 VM events and one private-region query per quiet camp, in memory."""
from collections import Counter,defaultdict
from array import array
from bisect import bisect_left,bisect_right
import hashlib
import json
from pathlib import Path
import re
import secrets
import struct
import time

PAGE=4096
SIZES=(16580608,33554432)
EVENT=struct.Struct("<QIIQQI")
MAX_BUFFER=16*1048576


def bits_for(spans):
    bits=0
    for start,n in spans:bits|=((1<<n)-1)<<start
    return bits


def relative_runs(bits):
    result=[]
    while bits:
        start=(bits&-bits).bit_length()-1
        high=bits>>start
        n=(high^(high+1)).bit_length()-1
        result.append([start,n])
        bits^=((1<<n)-1)<<start
    return result


def affected(e,base,size):
    q,tid,op,addr,n,flags=e
    if n==0:
        return (1<<(size//PAGE))-1 if base<=addr<base+size else 0
    a,b=max(addr,base),min(addr+n,base+size)
    if b<=a:return 0
    lo,hi=(a-base)//PAGE,(b-base+PAGE-1)//PAGE
    return ((1<<(hi-lo))-1)<<lo


def select_source(previous,current,base,size,born,events,quality):
    """Partition newly visible pages. Each receives one attribution or one uncertainty reason."""
    active=[(e,b) for e in events if (b:=affected(e,base,size))]
    pending=born
    results=[]
    def take(mask,status,e=None):
        nonlocal pending
        mask&=pending
        if mask:
            pending^=mask
            results.append((mask,status,e))
    if not quality:
        take(pending,"trace_quality_incomplete")
        return results
    full_lifecycle=any(e[2]==99 and e[5]&0x8000 for e,_ in active)
    reservations=[e for e,_ in active if e[2]==98 and e[5]&0x2000]
    if full_lifecycle:
        take(pending,"reservation_released_or_reused")
        return results
    old_capacity=previous["sizes"].get(base)
    if old_capacity==size:
        if reservations:take(pending,"reservation_created_again_or_placeholder_changed")
    elif (old_capacity is not None or len(reservations)!=1
            or reservations[0][3]!=base or reservations[0][4]<size):
        take(pending,"new_capacity_without_unambiguous_reservation_origin")
    if not pending:return results
    for e,mask in active:
        if e[0]<=previous["end"] or e[0]>=current["start"]:
            take(mask,"scan_boundary_activity")
    by_q=defaultdict(list)
    for e,mask in active:
        if previous["end"]<e[0]<current["start"]:
            by_q[e[0]].append((e,mask))
    for q in sorted(by_q,reverse=True):
        if not pending:break
        bucket=by_q[q]
        used=tied=0
        for e,mask in bucket:
            tied|=used&mask
            used|=mask
        take(tied,"same_clock_tick_multiple_operations")
        for e,mask in bucket:
            op,flags=e[2],e[5]
            if op==98 and flags&0x1000 and e[4] and e[3]%PAGE==0 and e[4]%PAGE==0:
                take(mask,"last_observed_commit",e)
            elif op==99 and flags&0x4000:take(mask,"last_event_decommit_conflicts_with_endpoint")
            elif op==98 and flags==0x2000:continue
            else:take(mask,"unknown_or_unaligned_operation")
    take(pending,"no_observed_commit")
    return results


def continued_masks(current,next_snap,base,size,mask,events,quality):
    if next_snap is None:return [(mask,"no_following_camp")]
    kept=mask&next_snap["pages"].get((size,base),0)
    if not quality:return [(mask&~kept,"absent_at_following_camp"),(kept,"same_position_trace_incomplete")]
    recovered=boundary=recommitted=0
    for e in events:
        touched=affected(e,base,size)
        if not touched:continue
        if e[2]==99 and e[5]&0x8000 or e[2]==98 and e[5]&0x2000:
            recovered|=kept
        elif e[2]==99 or e[2]==98 and not e[5]&0x1000:
            recovered|=touched
        else:
            recommitted|=touched
        if e[0]<=current["end"] or e[0]>=next_snap["start"]:
            boundary|=touched
    return [(mask&~kept,"absent_at_following_camp"),(kept&recovered,"same_position_with_intervening_release_or_change"),
            (kept&boundary&~recovered,"same_position_with_scan_edge_activity"),
            (kept&recommitted&~(recovered|boundary),"same_position_later_commit_without_observed_release"),
            (kept&~(recovered|boundary|recommitted),"same_position_without_observed_reversal")]


class CampSource:
    def __init__(self,room,owner):
        self.room,self.owner=room,owner
        self.folder=room/"performance/party-camp-source"
        self.folder.mkdir()
        self.salt=secrets.token_bytes(32)
        self.data=bytearray()
        self.skipped=0
        self.seen=0
        self.omitted=array("Q")
        self.omitted_count=0
        self.omitted_min=self.omitted_max=None
        self.snapshots=[]
        self.errors=[]
        self.cycle=0

    def event(self,q,tid,op,address,size,flags):
        self.seen+=1
        if not address or len(self.data)+EVENT.size>MAX_BUFFER:
            self.skipped+=1
            return
        self.data.extend(EVENT.pack(q,tid,op,address,size,flags))

    def omitted_after_exit(self,qpc):
        self.omitted_count+=1
        self.omitted_min=qpc if self.omitted_min is None else min(self.omitted_min,qpc)
        self.omitted_max=qpc if self.omitted_max is None else max(self.omitted_max,qpc)
        if len(self.omitted)<100000:self.omitted.append(qpc)

    def poll(self,hz):
        # Poll only the existing P1 camp observer's checkpoint file. Its quiet scan normally ends at enter+3 s.
        path=self.room/f"performance/party-soak-camp-regions/P1_camp{self.cycle}.json"
        if not path.is_file():return
        try:ref=json.loads(path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError,json.JSONDecodeError):return
        cycle=self.cycle
        self.cycle+=1
        if (ref["cycle"]!=cycle or ref["pid"]!=self.owner["pid"] or
                ref["process_start_filetime"]!=self.owner["process_start_filetime"]):
            self.errors.append(dict(cycle=cycle,error="existing camp snapshot owner mismatch"))
            return
        if time.perf_counter()>ref["enter_qpc_s"]+5.5:
            self.errors.append(dict(cycle=cycle,error="missed quiet camp scan"))
            return
        from party_soak_regions import query,CONFIG
        if CONFIG.page_size!=PAGE:raise ValueError("Unexpected system page size")
        spans=defaultdict(list)
        start=round(time.perf_counter()*hz)
        all_groups=query(self.owner,spans)
        end=round(time.perf_counter()*hz)
        pages={}
        for base,(size,live) in all_groups.items():
            if size not in SIZES:continue
            bits=bits_for(spans.get(base,[]))
            if bits.bit_count()*PAGE!=live or bits.bit_length()*PAGE>size:
                self.errors.append(dict(cycle=cycle,error="inconsistent region geometry"))
                return
            pages[size,base]=bits
        shot=dict(cycle=cycle,start=start,end=end,sizes={b:s for b,(s,n) in all_groups.items()},pages=pages)
        self.snapshots.append(shot)
        summary={str(size):sum(v.bit_count()*PAGE for (s,b),v in pages.items() if s==size) for size in SIZES}
        self.write(f"camp{cycle}.json",dict(run=self.room.name,pid=self.owner["pid"],
            creation_filetime=self.owner["process_start_filetime"],cycle=cycle,start_qpc=start,end_qpc=end,
            regular_scan_end_qpc=round(ref["finish_qpc_s"]*hz),extra_scan_committed_B=summary,
            regular_scan_committed_B={str(s):ref["by_reservation_size_B"].get(str(s),{}).get("committed_B",0) for s in SIZES},
            pages={str(s):{self.tag(b):relative_runs(m) for (cap,b),m in pages.items() if cap==s} for s in SIZES}))

    def tag(self,base):
        data=self.owner["pid"].to_bytes(4,"little")+base.to_bytes(8,"little")
        return hashlib.blake2s(data,key=self.salt,digest_size=16).hexdigest()

    def write(self,name,record):
        path=self.folder/name
        temporary=path.with_suffix(".tmp")
        temporary.write_text(json.dumps(record,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
        temporary.replace(path)

    def post_trial(self,scans,ev,transitions,hz,checked,tail_count):
        if not self.owner.get("log") or len(scans)<3:
            return dict(status="missing_native_log_or_warm_scans")
        marks={}
        expected={"idle":"idle","odd":"engine","even":"idle","lua":"lua"}
        with (self.room/self.owner["log"]).open("rb") as log:
            for line in log:
                if b" event=PARTY_CAMP_COLLECT_" not in line:continue
                fields={k.decode():v.decode() for k,v in re.findall(rb"\b(\w+)=([^\s]+)",line)}
                event=fields["event"].removeprefix("PARTY_CAMP_COLLECT_")
                if event not in ("BEGIN","RETURN","SETTLED"):continue
                stage=fields["stage"]
                if (fields["client"]!="1" or fields["run"]!=self.room.name or stage not in expected
                        or (stage,event) in marks or event=="RETURN" and
                        (fields.get("ok")!="1" or fields.get("action")!=expected[stage])):
                    raise ValueError("Invalid P1 post-trial marker")
                marks[stage,event]=int(fields["counter_ns"])
        if len(marks)!=12:return dict(status="incomplete_final_camp_markers",observed_marks=len(marks))
        spans=[(stage,*(marks[stage,k] for k in ("BEGIN","RETURN","SETTLED"))) for stage in expected]
        clock=[t for stage,a,b,c in spans for t in (a,b,c)]
        if clock!=sorted(clock) or scans[-1]["end"]*1000000000>clock[0]*hz:
            raise ValueError("P1 final-camp markers out of order")
        last=scans[-1]
        end=clock[-1]*hz//1000000000
        post=[e for e in ev if last["start"]<=e[0]<=end]
        omitted=tail_count(last["start"],end)
        def stage_name(q):
            ns=q*1000000000//hz
            for stage,a,b,c in spans:
                if a<=ns<=b:return stage+"_"+expected[stage]+"_call"
                if b<ns<=c:return stage+"_"+expected[stage]+"_settling"
            return "outside_marked_post_trial_windows"
        root={}
        for step in transitions:
            if step["camps"][0]<1:continue
            for r in step["rows"]:
                root.setdefault((step["camps"][1],r["capacity_B"],r["reservation_tag"]),[]).append(r)
        positions=[]
        for (size,base),final in last["pages"].items():
            tag=self.tag(base)
            continuous=final
            changes=[]
            used_by_q={}
            tied_by_q={}
            for e in post:
                touched=affected(e,base,size)
                if not touched:continue
                q=e[0]
                covered=final if e[2]==99 and e[5]&0x8000 or e[2]==98 and e[5]&0x2000 else touched
                tied_by_q[q]=tied_by_q.get(q,0)|(used_by_q.get(q,0)&covered)
                used_by_q[q]=used_by_q.get(q,0)|covered
                changes.append((e,touched))
            for i in range(len(scans)-1,1,-1):
                current,prior=scans[i],scans[i-1]
                born=continuous&~prior["pages"].get((size,base),0)
                continuous&=prior["pages"].get((size,base),0)
                if not born:continue
                roots=root.get((current["cycle"],size,tag),[])
                if sum((born&bits_for(r["pages"])).bit_count() for r in roots)!=born.bit_count():
                    raise ValueError("Warm source ranges disagree with final camp")
                earlier=[e for e in ev if current["start"]<=e[0]<=last["end"]] if i<len(scans)-1 else []
                transit=(continued_masks(current,last,base,size,born,earlier,checked and
                        tail_count(current["start"],last["end"])==0) if i<len(scans)-1 else [(born,"born_at_final_camp")])
                for r in roots:
                    for surviving,history in transit:
                        pending=born&bits_for(r["pages"])&surviving
                        if not pending:continue
                        repeats=0
                        def emit(bits,status,e=None):
                            if not bits:return
                            row=dict(capacity_B=size,reservation_tag=tag,pages=relative_runs(bits),bytes=bits.bit_count()*PAGE,
                                newly_visible_camps=[prior["cycle"],current["cycle"]],source_status=r["status"],
                                between_origin_and_final=history,first_observed_post_camp_action=status)
                            if "commit_qpc" in r:row.update(source_qpc=r["commit_qpc"],source_tid=r["tid"])
                            if e:row.update(action_qpc=e[0],action_tid=e[1],operation=e[2],flags=e[5],stage=stage_name(e[0]))
                            positions.append(row)
                        for e,touch in changes:
                            if not pending:break
                            q,tid,op,address,length,flags=e
                            whole=op==99 and flags&0x8000 or op==98 and flags&0x2000
                            touched=pending&(pending if whole else touch)
                            if not touched:continue
                            ties=touched&tied_by_q[q]
                            emit(ties,"multiple_lifecycle_operations_same_qpc")
                            pending&=~ties
                            touched&=~ties
                            if not touched:continue
                            if q<=last["end"]:status="scan_edge_action"
                            elif op==99 and flags==0x8000 and address==base:status="release_entire_reservation"
                            elif op==99 and flags==0x4000 and length>0 and address%PAGE==0 and length%PAGE==0:
                                status="decommit"
                            elif op==98 and flags&0x1000 and not flags&0x2000:
                                repeats|=touched
                                continue
                            else:status="ambiguous_lifecycle_operation"
                            emit(touched&~repeats,status,e)
                            emit(touched&repeats,status+"_after_another_commit",e)
                            pending&=~touched
                        emit(pending&~repeats,"no_observed_decommit_or_release")
                        emit(pending&repeats,"another_commit_without_observed_decommit_or_release")
        return dict(status="closed",run=self.room.name,pid=self.owner["pid"],creation_filetime=self.owner["process_start_filetime"],
            checked_vm_stream=checked,tail_omissions_from_final_scan_through_lua_settled=omitted,
            final_camp=last["cycle"],stages_ns={s:[a,b,c] for s,a,b,c in spans},positions=positions)

    def finish(self,receipt):
        checked=(not self.skipped and receipt["read_status"]==[0] and not receipt["errors"]
            and not receipt["guard_exit"] and not any(receipt[k] for k in ("events_lost","realtime_buffers_lost","consumer_events_lost"))
            and self.seen==receipt["rows"].get("1",0) and self.omitted_count==receipt["after_exit_omitted"].get("1",0))
        omitted=sorted(self.omitted)
        def tail_count(a,b):
            if self.omitted_min is None or self.omitted_min>b or self.omitted_max<a:return 0
            if len(omitted)!=self.omitted_count:return None
            return bisect_right(omitted,b)-bisect_left(omitted,a)
        ev=sorted(EVENT.iter_unpack(self.data),key=lambda e:e[0])
        self.data.clear()
        transitions=[]
        scans=self.snapshots
        for i in range(1,len(scans)):
            prev,cur=scans[i-1:i+1]
            later=scans[i+1] if i+1<len(scans) else None
            active=[e for e in ev if prev["start"]<=e[0]<=cur["end"]]
            following=[e for e in ev if cur["start"]<=e[0]<=later["end"]] if later else []
            consecutive=cur["cycle"]==prev["cycle"]+1
            omitted_here=tail_count(prev["start"],cur["end"])
            omitted_later=tail_count(cur["start"],later["end"]) if later else None
            rows=[]
            totals=Counter()
            for (size,base),mask in cur["pages"].items():
                born=mask&~prev["pages"].get((size,base),0)
                if not born:continue
                tag=self.tag(base)
                provenance=select_source(prev,cur,base,size,born,active,checked and consecutive and omitted_here==0)
                carry=continued_masks(cur,later,base,size,born,following,checked and omitted_later==0 and
                                     (not later or later["cycle"]==cur["cycle"]+1))
                for bits,status,e in provenance:
                    for after,fate in carry:
                        section=bits&after
                        if not section:continue
                        record=dict(capacity_B=size,reservation_tag=tag,pages=relative_runs(section),bytes=section.bit_count()*PAGE,
                                    status=status,following_checkpoint=fate)
                        if e is not None:record.update(commit_qpc=e[0],tid=e[1],flags=e[5])
                        rows.append(record)
                        totals[size]+=record["bytes"]
            expected={s:sum((v&~prev["pages"].get((s,b),0)).bit_count()*PAGE for (c,b),v in cur["pages"].items() if s==c) for s in SIZES}
            if any(totals[k]!=v for k,v in expected.items()):raise ValueError("Source classification does not reconcile")
            transitions.append(dict(camps=[prev["cycle"],cur["cycle"]],following_camp=later["cycle"] if later else None,
                                    source_interval_tail_omissions=omitted_here,following_interval_tail_omissions=omitted_later,
                                    new_positions_B=expected,rows=rows))
        self.write("matched.json",dict(run=self.room.name,pid=self.owner["pid"],creation_filetime=self.owner["process_start_filetime"],
            frequency_hz=receipt["frequency_hz"],checked_vm_stream=checked,p1_rows=self.seen,buffer_dropped=self.skipped,
            after_exit_omitted_p1=self.omitted_count,earliest_omitted_native_qpc=self.omitted_min,
            latest_omitted_native_qpc=self.omitted_max,errors=self.errors,camps=[s["cycle"] for s in scans],transitions=transitions))
        try:
            final=self.post_trial(scans,ev,transitions,receipt["frequency_hz"],checked,tail_count)
        except (KeyError,IndexError,ValueError,OSError) as exc:
            final=dict(status="post_trial_unavailable",reason=str(exc))
        self.write("final_gc.json",final)
        self.snapshots.clear()
