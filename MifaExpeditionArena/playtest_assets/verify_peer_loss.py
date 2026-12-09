"""Audit a two-seat interruption against both original logs and the physical Y3 slot-2 accounts."""
import argparse
import hashlib
from ipaddress import ip_address
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_account_storage import checksum, contents
from verify_fault_pair import case, explicit_session, session_arm, settlement
from verify_orb_mod import events, one, read, require
from verify_round import ordered


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def snapshot_accounts(storage_path, folder, when, *, profile_run=None):
    """Call before launch and after process cleanup. Retain only this room's two account namespaces."""
    storage_path, folder = Path(storage_path), Path(folder)
    run = folder.name
    require(re.fullmatch(r"[0-9a-f]{32}", run) and when in ("before", "after"), "Invalid run or phase")
    raw = storage_path.read_bytes()
    archive = json.loads(raw.decode("utf-8-sig"))
    profile_run = run if profile_run is None else profile_run
    require(re.fullmatch(r"[0-9a-f]{32}", profile_run), "Invalid account namespace")
    root = "A33NT" + profile_run
    key_pattern = re.compile(r"(?:C[AB][1-9]\d*K)?" + root + r"(?:H|V1|[MPQU].+)")
    journal_pattern = re.compile(r"(?:C[AB][1-9]\d*K)?" + root + "HJ")
    result = {"run": run, "when": when, "source_sha256": hashlib.sha256(raw).hexdigest(),
              "namespace": "T" + profile_run, "slot": 2, "seats": {}}
    for seat in (1, 2):
        owners = [entry for entry in archive.values() if entry.get("role_id") == seat]
        require(len(owners) <= 1, f"Ambiguous physical P{seat} account")
        archive_slots = owners[0].get("archive", {}) if owners else {}
        slot = archive_slots.get("2")
        fields = {}
        if slot is not None:
            require(slot.get("data_type") == 4, "Expected native real-time table in slot 2")
            values = slot["data_value"]
            fields = json.loads(values) if isinstance(values, str) else values
            require(isinstance(fields, dict), "Invalid native account table")
        journal = archive_slots.get("3",{}).get("data_value",{})
        journal = json.loads(journal) if isinstance(journal,str) else journal
        require(isinstance(journal,dict),"Invalid native handoff table")
        result["seats"][str(seat)] = {"owner_present": bool(owners), "slot_present": slot is not None,
                                      "fields": {k: v for k,v in fields.items() if key_pattern.fullmatch(k)},
                                      "handoff_fields": {k:v for k,v in journal.items() if journal_pattern.fullmatch(k)}}
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"peer-accounts-{when}.json"
    with path.open("x", encoding="utf8") as out:
        json.dump(result, out, ensure_ascii=False, indent=2)
        out.write("\n")
    return result


def disk_accounts(folder, run):
    images = {}
    for label in ("before", "after"):
        disk = read_json(folder / f"peer-accounts-{label}.json")
        require((disk["run"], disk["when"], disk["slot"], disk["namespace"]) == (run, label, 2, "T"+run)
                and set(disk["seats"]) == {"1","2"} and re.fullmatch("[0-9a-f]{64}",disk["source_sha256"]),
                "Foreign or incomplete physical account snapshot")
        images[label] = disk
    require(all(not s["fields"] for s in images["before"]["seats"].values()), "Room reused an existing test ledger")
    return images


def physical_ledger(fields, run, seat, total, signature):
    root = "A33NT"+run
    if not fields:
        return {"revision":0,"balance":0,"settlements":0}
    require(set(k for k in fields if k.startswith(root)) == {root+"H"}, f"P{seat} has unexpected indexed operations")
    head,_,_ = contents(fields,root+"H")
    digest = head.pop("checksum")
    require(checksum(json.dumps(head, ensure_ascii=False, separators=(",",":"), sort_keys=True)) == digest,
            "Account checksum mismatch")
    op = head["last_op"]
    receipt = op["receipt"]
    require(head["version"] == 2 and not head["migrated"] and head["rank"] == 0 and head["revision"] == 1
            and head["balance"] == total and head["last"] == receipt and op["kind"] == "settle"
            and op["id"] == receipt["match_id"] == run+".r1" and receipt["outcome"] == "loss"
            and receipt["total"] == total and receipt["base"] == 40 and receipt["bonus"] == total-40
            and receipt["seal_success"] is (total==100) and head["hunt_unlocked"] is (total==100)
            and receipt["unlocked_now"] is (total==100) and op["signature"] == signature,
            f"P{seat} asset/revision/match/signature differs; expected one settlement")
    return {"revision":1,"balance":total,"settlements":1,"match":op["id"],"checksum":digest}


def wait_evidence(host, armed, chosen):
    batch = armed["batch"]
    opening = one(host,"CHOICE_OPEN",batch=batch)
    deadline = int(opening["deadline"])
    require(deadline-int(opening["clock"]) == 400, "Choice did not use the ordinary 20-second deadline")
    closed = events(host,"CHOICE_CLOSE",batch=batch)
    awards = events(host,"CHOICE_APPLIED",batch=batch,player=2)
    exits = events(host,"HERO_LEFT",round=1,player=2)
    at_result=[r for r in exits if r.get("reason")=="settlement_unresponsive"]
    if at_result:
        require(len(at_result)==1,"Seat retired repeatedly at settlement")
        absent=one(host,"TRAINING_SEAT_UNRESPONSIVE",round=1,player=2)
        timeout=one(host,"TRAINING_SAVE",round=1,player=2,status="failed",code="timeout")
        ordered(one(host,"TRAINING_LOCK",round=1),timeout,absent,at_result[0])
        exits=[r for r in exits if r not in at_result]
    engine = events(host,"FAULT_ENGINE_SEAT",seat=2)
    observed = events(host,"FAULT_NATIVE_LEAVE",seat=2)
    states = events(host,"FAULT_PEER_STATUS")
    result = {"deadline_clock":deadline,"p1_card":chosen["option"],"p2_card_awards":len(awards),
              "p2_native_events":engine,"p2_game_departures":[r.get("reason") for r in exits],
              "p2_states":[r.get("p2") for r in states]}
    if len(awards) > 1:
        return {**result, "outcome":"duplicate_card"}
    if exits and any(r.get("reason") not in ("native_leave","native_disconnect","offline_status") for r in exits):
        return {**result,"outcome":"scripted_or_unverified_removal"}
    if not closed:
        return {**result, "outcome":"wait_not_released"}
    require(len(closed)==1, "Choice batch closed more than once")
    close = closed[0]
    ordered(armed,close)
    passed={r.get("name") for r in events(host,"FAULT_PROBE_CASE",**{"pass":1})}
    if not {"survivor_resumed","card_duplicate"} <= passed:
        return {**result,"closed_clock":int(close["clock"]),"outcome":"wait_closed_recovery_unverified"}
    resume = case(host,"survivor_resumed",frozen=armed["frozen"])
    require(int(resume["resumed"])>int(armed["frozen"]),"Survivor battle clock failed to advance")
    replay = case(host,"card_duplicate",batch=batch,reward=chosen["reward"],option=chosen["option"],status="already_submitted")
    ordered(close,resume,replay)
    result.update({"resumed_tick":int(resume["resumed"]),"closed_clock":int(close["clock"])})
    if awards and awards[0]["origin"] == "timeout":
        require(int(awards[0]["clock"])==int(close["clock"])==deadline, "Timeout applied before the production deadline")
        retry = case(host,"peer_timeout_replay",batch=batch,reward=awards[0]["reward"],option=awards[0]["option"],
                     status="already_submitted")
        ordered(armed,awards[0],close,retry)
        return {**result,"outcome":"choice_timeout","p2_state_on_resume":int(retry["p2_state"])}
    removed = events(host,"CHOICE_LEFT",player=2,batch=batch)
    verified_states = [r for r in observed if r.get("state") in ("2","3","4")]
    if not (len(exits)==len(removed)==1 and len(observed)==1 and (engine or verified_states)):
        return {**result,"outcome":"departure_unverified","reason":"game logic removal lacks corroborating native seat evidence"}
    reason=exits[0]["reason"]
    if reason not in {"native_disconnect","native_leave","offline_status"} or any(r["reason"]!=reason for r in observed):
        return {**result,"outcome":"departure_unverified","reason":"seat removed by script or source is inconsistent"}
    require(not awards and int(close["clock"])<deadline, "P2 awarded or waiting resolved at deadline")
    require(resume["reason"]==reason and all(r["_index"]>armed["_index"] for r in observed+engine),"Late/mixed seat evidence")
    require(reason=="offline_status" and verified_states or any(r.get("callback")==reason and r.get("stage")=="waiting_peer"
            and r["_index"]<resume["_index"] for r in engine),
            "Game departure and native source differ")
    ordered(armed,removed[0],close,resume)
    ordered(armed,exits[0],resume)
    return {**result,"outcome":"engine_departure_before_deadline","reason":reason,
            "counter_ns":int(observed[0]["counter_ns"])}


def signature(payload, total):
    return "|".join([*(payload[k] for k in ("player","outcome","reason","ticks","kills","personal_kills",
                                           "level","xp","total_xp")), "1" if total==100 else "0"])


def reward_evidence(host, images, run, suite):
    total = 100 if suite == "dropevent" else 40
    account = images["after"]["seats"]
    payloads = events(host,"TRAINING_PAYLOAD",match=run+".r1")
    seats = [p["player"] for p in payloads]
    if len(seats)!=len(set(seats)):
        return {"outcome":"duplicate_payload","recipients":seats}
    ledgers = {}
    for seat in (1,2):
        physical=account[str(seat)]
        fields = physical["fields"]
        location={"owner_present":physical["owner_present"],"slot_present":physical["slot_present"]}
        commits = events(host,"ACCOUNT_OPERATION",seat=seat,action="settle",status="submitted")
        if not fields:
            ledgers[str(seat)] = {**location,"settlements":0,"reported_commits":len(commits),
                                  "balance":None if not physical["slot_present"] else 0,
                                  "revision":None if not physical["slot_present"] else 0}
            continue
        head,_,_ = contents(fields,"A33NT"+run+"H")
        digest = head.pop("checksum")
        require(digest==checksum(json.dumps(head,ensure_ascii=False,separators=(",",":"),sort_keys=True)),
                "Physical head checksum differs")
        if head["balance"]>total and head["revision"]>1:
            return {"outcome":"excess_durable_credit","seat":seat,"balance":head["balance"],"expected_balance":total,
                    "revision":head["revision"],"reported_commits":len(commits)}
        if len(commits)>1:
            return {"outcome":"duplicate_submission","seat":seat,"reported_commits":len(commits),"balance":head["balance"]}
        payload = one(host,"TRAINING_PAYLOAD",match=run+".r1",player=seat,outcome="loss",reason="all_down",reward=total)
        ledgers[str(seat)] = {**location,**physical_ledger(fields,run,seat,total,signature(payload,total))}
        require(len(commits)==1 and int(commits[0]["balance"])==total and commits[0]["revision"]=="1",
                "Physical credit lacks its unique positive account commit")
    if not seats:
        require(all(s["settlements"]==0 for s in ledgers.values()),"Durable credit without terminal result")
        return {"outcome":"settlement_not_reached","seats":ledgers}
    require(set(seats) in ({"1"},{"1","2"}),"Unexpected settlement recipients")
    if not ledgers["1"]["settlements"]:
        return {"outcome":"host_reward_not_persisted","recipients":seats,"seats":ledgers}
    p1 = events(host,"ACCOUNT_OPERATION",seat=1,action="settle")
    require([(r["status"],int(r["balance"]),int(r["revision"])) for r in p1] ==
            [("write_failed",0,0),("submitted",total,1),("already_present",total,1)],
            "Host failure, retry and replay do not reconcile")
    retry=one(host,"ROUND_INPUT_SYNC",source=1,action="retry",attempt=1,accepted=1,origin="ui")
    ordered(one(host,"FAULT_WRITE_REJECTED",seat=1),p1[0],
            one(host,"TRAINING_SAVE",player=1,attempt=1,status="failed",code="write_failed"),
            case(host,"write_retry_visible",error="write_failed",attempt=1,balance=0,revision=0),
            one(host,"ROUND_NATIVE_PROBE",source=1,action="retry"),retry,p1[1],
            one(host,"TRAINING_SAVE",player=1,attempt=2,status="saved",code="submitted"),p1[2],
            case(host,"settlement_replayed",status="already_present",revision=1,balance=total))
    summary=one(host,"FAULT_SETTLEMENT_SEATS",p1_rev=1,p1_balance=total,p2_payload=int("2" in seats))
    transitions={
        "native_return_button":events(host,"ROUND_NATIVE_PROBE",source=1,action="return"),
        "return_sent":events(host,"ROUND_INPUT_SENT",source=1,action="return",round=1,origin="ui"),
        "next_round_prepare":events(host,"TRAINING_PHASE",round=2,match=run+".r2",phase="prepare"),
        "return_accepted":events(host,"ROUND_INPUT_SYNC",source=1,action="return",round=1,origin="ui",accepted=1),
        "next_round_account_load":events(host,"ACCOUNT_OPERATION",round=2,seat=1,action="load",status="loaded",balance=total,revision=1),
        "camp_confirmed":[r for r in events(host,"FAULT_PROBE_CASE",round=2,roster="1",balance=total,revision=1,**{"pass":1})
                          if r.get("name")=="prepare_reload"],
    }
    missing=[key for key,rows in transitions.items() if not rows]
    returned=summary["return_ready"]=="1" and not missing
    if returned:
        require(all(len(rows)==1 for rows in transitions.values()),"Repeated return or ambiguous camp verification")
        ordered(summary,*(rows[0] for rows in transitions.values()))
    if set(seats)=={"1"} and returned:
        settlement(host,run,total,{"seat":1,"slot":2,"namespace":"T"+run,"fields":account["1"]["fields"]})
    outcome="exactly_once" if all(ledgers[s]["settlements"]==1 for s in seats) else "host_once_peer_no_disk_receipt"
    return {"outcome":outcome,"recipients":seats,"seats":ledgers,"return_ready":int(summary["return_ready"]),
            "p2_save_status":summary["p2_save"],"host_retry_and_replay":True,
            "returned_and_reloaded":returned,"missing_camp_evidence":missing}


def interruption(folder, suite, run, paths, logs, armed):
    proof=read_json(folder/"peer-transport.json")
    clean=read_json(folder/"cleanup.json")
    require(proof["run"]==clean["run"]==run and proof["suite"]==suite and proof["seat"]==2 and
            proof["mode"] in ("native","transport") and proof["before_cleanup"] is True, "Wrong supervisor receipt")
    require(clean["remaining"]==0 and clean["verified_after_supervisor_cleanup"] is True
            and clean["pid"]==proof["job_root_pid"]>0,"Failed process cleanup or mismatched private job")
    seats=proof["seats"]
    require(set(seats)=={"1","2"} and seats["1"]["pid"]!=seats["2"]["pid"],"Expected distinct room PIDs")
    for seat,(path,arm) in enumerate(zip(paths,armed),1):
        owner=seats[str(seat)]
        require(owner["log"]==path.name and owner["pid"]>0 and owner["creation_filetime"]>0 and
                arm["method"]==proof["mode"] and arm["batch"]==proof["batch"] and int(arm["frozen"])==int(proof["frozen"]),
                "Wrong seat/log/PID or disagreement before the intervention")
    earliest=max(int(r["counter_ns"])/1e9 for r in armed)
    require(earliest<=proof["armed_qpc_s"]<=proof["action_qpc_s"]<=clean["qpc_s"],"Run/cleanup clock mismatch")
    call=events(logs[1],"FAULT_PEER_EXIT_CALL",seat=2,suite=suite,batch=armed[0]["batch"])
    method=proof["method"]
    source={"method":method,"p2_pid":seats["2"]["pid"],"p1_pid":seats["1"]["pid"],"job_pid":proof["job_root_pid"],
            "transport_cut":False,"both_processes_cleaned":True,"cleanup_qpc_s":clean["qpc_s"],
            "p2_alive_before_cleanup":proof["p2_alive_before_cleanup"],"action_start_qpc_s":proof["armed_qpc_s"]}
    if method=="native_exit_requested_by_p2":
        require(len(call)==1 and call[0]["api"]=="player.exit_game" and call[0]["state"]=="1" and proof["mode"]=="native"
                and proof["transport_cut"] is False and int(call[0]["counter_ns"])==proof["p2_native_call_ns"],
                "Missing verified voluntary P2 native call")
        ordered(armed[1],call[0])
        when=int(call[0]["counter_ns"])/1e9
        confirmed=(proof.get("p2_exit_code")==0 and proof.get("p2_alive_before_cleanup") is False and
                   when<=proof.get("p2_observed_exit_qpc_s",0)<=clean["qpc_s"])
        return {**source,"outcome":"voluntary_exit" if confirmed else "voluntary_request_only","action_start_qpc_s":when}
    require(not call and proof["mode"]=="transport", "Voluntary exit conflicts with transport evidence")
    if method=="abrupt_p2_process_only":
        require(proof["transport_cut"] is False and proof["p2_exit_code"]==65 and proof["p2_alive_before_cleanup"] is False
                and proof["reason"]=="no_unique_room_tcp_link" and len(proof["links_before"])!=1
                and proof["action_qpc_s"]<=proof["p2_observed_exit_qpc_s"]<=clean["qpc_s"],
                "Unconfirmed abrupt exit; cannot establish transport interruption")
        return {**source,"outcome":"process_exit_only","p2_loopback_rows":proof["p2_loopback_rows"]}
    require(method=="reset_verified_room_loopback" and len(proof["links_before"])==1,"Unknown transport intervention")
    link=proof["links_before"][0]
    require(link["p2_pid"]==seats["2"]["pid"] and link["remote_pid"]>0 and link["remote_pid"]!=link["p2_pid"]
            and 0<link["local_port"]<=65535 and 0<link["remote_port"]<=65535 and
            ip_address(link["local_ip"]).is_loopback and ip_address(link["remote_ip"]).is_loopback
            and ((link["topology"]=="direct_p1" and link["remote_pid"]==seats["1"]["pid"]) or
                 (link["topology"]=="shared_room_listener" and link["remote_pid"]!=seats["1"]["pid"])),
            "Unattributed or invalid transport link")
    endpoints=("p2_pid","local_ip","local_port","remote_ip","remote_port","remote_pid")
    gone=all(any(a[k]!=link[k] for k in endpoints) for a in proof["links_after"])
    require(proof["transport_cut"] is gone,"Contradictory connection state")
    isolated=gone and proof["p2_alive_after"] is True
    return {**source,"outcome":"room_link_cut" if isolated else "room_link_cut_unverified",
            "transport_cut":isolated,"topology":link["topology"]}


def verify(suite,folder):
    folder=Path(folder)
    run=folder.name
    require(suite in ("dropchoice","dropevent") and re.fullmatch("[0-9a-f]{32}",run), "Expected the original room folder")
    paths=sorted(folder.glob("lua_player0[12]_*.log"))
    if not paths:
        proof=read_json(folder/"peer-transport.json")
        clean=read_json(folder/"cleanup.json")
        disk=disk_accounts(folder,run)
        require(proof["run"]==clean["run"]==run and proof["suite"]==suite and proof["seats"]=={}
                and proof["before_cleanup"] is True and "action_qpc_s" not in proof and "method" not in proof
                and clean["pid"]==proof["job_root_pid"]>0 and clean["remaining"]==0
                and clean["verified_after_supervisor_cleanup"] is True
                and all(not s["fields"] for s in disk["after"]["seats"].values()),
                "Missing logs after a bound intervention; cannot classify as room startup failure")
        return {"passed":False,"voluntary_departure_verified":False,"room":run,"suite":suite,
                "intervention":{"outcome":"no_native_clients_bound","job_pid":clean["pid"],"job_cleanup_remaining":0,
                                "cleanup_qpc_s":clean["qpc_s"]},
                "waiting":{"outcome":"not_reached"},"settlement":{"outcome":"no_room_receipts"}}
    require(len(paths)==2,"Need both original client logs")
    logs=[read(path) for path in paths]
    for seat,rows in enumerate(logs,1):
        require({row["client"] for row in rows}=={str(seat)} and {row["run"] for row in rows}=={run},"Mixed client logs")
    host,peer=logs
    session,tokens,arm,applied=session_arm(host,suite,allow_host_timeout=True)
    other,peer_tokens,arm2,applied2=session_arm(peer,suite,allow_host_timeout=True)
    require(session==other and tokens==peer_tokens and all(arm[k]==arm2[k] for k in ("batch","frozen","method"))
            and all(applied[k]==applied2[k] for k in ("reward","option","clock")), "Two clients did not share this wait")
    batch=arm["batch"]
    pre=case(host,"card_before_interruption",reward=applied["reward"],option=applied["option"],status="already_submitted")
    ordered(applied,pre,arm)
    if suite=="dropevent":
        seal=case(host,"seal_before_interruption",batch=batch)
        require(seal["fact_tick"]==one(host,"SEAL_END",outcome="success",left=0)["tick"],"Replayed a different seal")
        ordered(pre,seal,arm)
    source=interruption(folder,suite,run,paths,logs,(arm,arm2))
    wait=wait_evidence(host,arm,applied)
    if wait["outcome"]=="engine_departure_before_deadline":
        require(wait["counter_ns"]/1e9>=source["action_start_qpc_s"],"Seat removal preceded the intervention")
    if wait["outcome"] in ("engine_departure_before_deadline","choice_timeout"):
        post=case(host,"post_interrupt_rewards",batch=batch,kind=arm["kind"],rank=pre["rank"])
        require(post["resolution"]==("production_choice_timeout" if wait["outcome"]=="choice_timeout" else wait["reason"]),
                "Replayed reward attributed to a different resolution")
        wait.update(card_rank=int(pre["rank"]),p2_state_after=int(post["p2_state"]),p2_present_after=int(post["peer_present"]))
        if wait["outcome"]=="engine_departure_before_deadline":
            require(post["peer_present"]=="0","Departed player remains active")
    images=disk_accounts(folder,run)
    reward=reward_evidence(host,images,run,suite)
    errors=events(host,"FAULT_PROBE_ERROR")+events(host,"FAULT_PROBE_PROBE_ERROR")+events(host,"FAULT_END",failures=1)
    departure=wait["outcome"]=="engine_departure_before_deadline"
    files=[*paths,*(folder/name for name in ("peer-transport.json","cleanup.json","peer-accounts-before.json",
                                             "peer-accounts-after.json"))]
    host_exit=folder/"session-exit.json"
    if host_exit.is_file():
        req=one(host,"FAULT_SESSION_REQUEST",seat=1,api="exit_game")
        explicit_session(host,run,suite,paths[0],host_exit,req["stage"],req["phase"],source["p1_pid"])
        exit_proof=read_json(host_exit)
        require(exit_proof["observed_exit_qpc_s"]<=read_json(folder/"cleanup.json")["qpc_s"],
                "P1 exit occurred after job cleanup")
        source["p1_zero_exit_before_cleanup"]=True
        source["p1_exit_phase"]=req["phase"]
        if reward.get("returned_and_reloaded"):
            ordered(case(host,"prepare_reload"),req)
        files.append(host_exit)
    else:
        source["p1_zero_exit_before_cleanup"]=None
    peer_disconnected = wait.get("reason") == "native_disconnect" or (
        wait.get("reason") == "offline_status" and wait.get("p2_state_after") in (2, 3))
    expected_recipients = ["1", "2"] if peer_disconnected else ["1"]
    account_ok = reward["outcome"] == "exactly_once" or (
        peer_disconnected and reward["outcome"] == "host_once_peer_no_disk_receipt")
    verified=(departure and account_ok and reward.get("recipients")==expected_recipients
              and reward.get("returned_and_reloaded") is True and source["p1_zero_exit_before_cleanup"] is True
              and source.get("p1_exit_phase")=="prepare" and not errors)
    local_return=(source["outcome"] in ("process_exit_only","room_link_cut") and reward.get("returned_and_reloaded") is True
                  and source.get("p1_exit_phase")=="prepare" and source.get("p1_zero_exit_before_cleanup") is True
                  and wait["outcome"] in ("choice_timeout","engine_departure_before_deadline")
                  and (not departure or verified) and reward["seats"]["1"]["settlements"]==1 and not errors)
    return {"passed":verified and source["outcome"]=="room_link_cut", "survivor_camp_verified":local_return,
            "voluntary_departure_verified":verified and source["outcome"]=="voluntary_exit","room":run,"suite":suite,
            "session":session,"batch":batch,"intervention":source,"waiting":wait,"settlement":reward,
            "scenario_errors":[r.get("detail",r.get("reason","unknown")) for r in errors],
            "input_sha256":{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in files}}


def cold_replay(folder,dll):
    """Use the project's Lua 5.4 runner to replay the actual payload against a read-only snapshot in a fresh VM."""
    folder=Path(folder)
    project=Path(__file__).resolve().parents[1]
    runner=project/"验收记录/T16-02_贯烛矢穿透与构筑_20261130/离线复跑/run_lua54.py"
    host,=folder.glob("lua_player01_*.log")
    with tempfile.TemporaryDirectory(prefix="MifaPeerReplay-") as tmp:
        work=Path(tmp)
        shutil.copyfile(host,work/"p1.log")
        shutil.copyfile(folder/"peer-accounts-after.json",work/"snapshot.json")
        result=subprocess.run([sys.executable,"-B","-X","utf8",str(runner),str(project),"replay_peer_loss_cold",str(dll)],
                              env={**os.environ,"MIFA_PEER_REPLAY_DIR":str(work)},capture_output=True,
                              encoding="utf8",timeout=30)
        require(result.returncode==0,(result.stderr+result.stdout).strip())
    return {"engine":"offline_fresh_lua54_vm","physical_fields_read_only":True,"observations":result.stdout.splitlines()}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite",choices=("dropchoice","dropevent"))
    parser.add_argument("folder",type=Path)
    parser.add_argument("--out",type=Path)
    parser.add_argument("--lua-dll",type=Path,help="Also replay the exact receipt in a fresh read-only Lua 5.4 VM")
    parser.add_argument("--require-transport",action="store_true",help="Exit unsuccessfully when only partial evidence was obtained")
    args=parser.parse_args()
    try:
        result=verify(args.suite,args.folder)
        if args.lua_dll:
            result["cold_replay"]=cold_replay(args.folder,args.lua_dll)
        document=json.dumps(result,ensure_ascii=False,indent=2)+"\n"
        if args.out:
            args.out.write_text(document,encoding="utf8")
        print(document,end="")
        if args.require_transport and not result["passed"]:
            sys.exit(1)
    except (ValueError,OSError,KeyError,TypeError,IndexError) as exc:
        parser.exit(1,f"Invalid or incomplete evidence: {exc}\n")
