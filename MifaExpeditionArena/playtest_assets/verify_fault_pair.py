"""Reconcile the two local Y3 logs, the supervisor's peer interruption and P1's isolated save."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_account_storage import checksum, contents
from verify_orb_mod import events, one, read, require
from verify_restart_ten import account_fields, write_json
from verify_round import ordered


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def case(rows, label, **fields):
    return one([r for r in rows if r.get("name") == label], "FAULT_PROBE_CASE", **{"pass": 1}, **fields)


def images(captures, suite, run, labels):
    result = {}
    if captures:
        for seat, stage in labels:
            path = captures/f"{suite}_{run}_p{seat}_{stage}.png"
            with Image.open(path) as picture:
                require(picture.format == "PNG" and min(picture.size)>100, "Invalid game screenshot")
                picture.verify()
            result[path.name] = sha(path)
    return result


def session_arm(rows, suite, allow_host_timeout=False):
    ready = one(rows, "READY", round=1, players=2, roster="1,2")
    peers = events(rows, "PEER", round=1)
    require(len(peers) == 2 and {r["source"] for r in peers} == {"1", "2"},
            "Missing local messages sent by both native test owners")
    kind = "level" if suite == "dropchoice" else "event"
    armed = one(rows, "FAULT_PEER_ARMED", suite=suite, peer=2, kind=kind, p1_submitted=1, p2_waiting=1)
    batch = armed["batch"]
    queue_event = "XP_REWARD_QUEUED" if kind == "level" else "SEAL_REWARD_QUEUED"
    queued = events(rows, queue_event, batch=batch)
    require(len(queued) == 2 and {r["player"] for r in queued} == {"1", "2"}, "Missing independent seat rewards")
    opening = one(rows, "CHOICE_OPEN", batch=batch)
    applied = one(rows, "CHOICE_APPLIED", batch=batch, player=1, origin="ui")
    awards = events(rows, "CHOICE_APPLIED", batch=batch)
    later = [r for r in awards if r is not applied]
    require(not later or (allow_host_timeout and len(later) == 1 and later[0]["player"] == "2"
            and later[0]["origin"] == "timeout"), "Unexpected award or duplicate P1 award")
    if later:
        ordered(armed, later[0])
    require(armed["tick"] == armed["frozen"] == applied["tick"] == opening["tick"], "Battle advanced during the choice")
    ordered(ready, opening, applied, armed)
    if suite == "dropevent":
        breaks = events(rows, "SEAL_BREAK", round=1)
        completed = one(rows, "SEAL_END", outcome="success", left=0, round=1)
        require(len(breaks) == 3 and len({r["actor"] for r in breaks}) == 3 and
                [r["left"] for r in breaks] == ["2", "1", "0"], "Seal completion lacks three distinct lethal hits")
        ordered(breaks[0], breaks[1], breaks[2], completed, opening)
    else:
        one(rows, "XP_LEVEL", batch=batch, level=2)
    return ready["session"], {r["source"]: r["token"] for r in peers}, armed, applied


def settlement(host, run, total, profile):
    match = run+".r1"
    locked = one(host, "TRAINING_LOCK", match=match, outcome="loss", reason="all_down")
    payload = one(host, "TRAINING_PAYLOAD", match=match, player=1, reward=total)
    require(len(events(host, "TRAINING_PAYLOAD", match=match)) == 1, "Departed player received a settlement")
    key = "A33NT"+run+"H"
    rejected = one(host, "FAULT_WRITE_REJECTED", key=key, seat=1)
    failure = one(host, "ACCOUNT_SAVE_ERROR", seat=1, code="write_failed")
    failed_ack = one(host, "TRAINING_SAVE", match=match, player=1, attempt=1, status="failed", code="write_failed")
    retry_available = case(host, "write_retry_visible", error="write_failed", balance=0, revision=0, attempt=1)
    retry = one(host, "ROUND_NATIVE_PROBE", source=1, action="retry")
    retried = one(host, "ROUND_INPUT_SYNC", source=1, action="retry", attempt=1, accepted=1, origin="ui")
    saved_ack = one(host, "TRAINING_SAVE", match=match, player=1, attempt=2, status="saved", code="submitted")
    ops = events(host, "ACCOUNT_OPERATION", action="settle", seat=1)
    require([(r["status"], r["balance"], r["revision"]) for r in ops] ==
            [("write_failed", "0", "0"), ("submitted", str(total), "1"), ("already_present", str(total), "1")],
            "Unexpected storage status, balance or revisions across failure, retry and replay")
    reloaded = one(host, "ACCOUNT_OPERATION", round=2, seat=1, action="load", status="loaded", balance=total, revision=1)
    ordered(locked, payload, rejected, failure, ops[0], failed_ack, retry_available, retry, retried, ops[1],
            saved_ack, ops[2], reloaded)
    require((profile["seat"], profile["slot"], profile["namespace"]) == (1, 2, "T"+run), "Wrong native save")
    fields = profile["fields"]
    require({k for k in fields if k.startswith("A33NT"+run)} == {key}, "Isolated save has additional transactions")
    head, _, _ = contents(fields, key)
    digest = head.pop("checksum")
    require(checksum(json.dumps(head, sort_keys=True, ensure_ascii=False, separators=(",", ":"))) == digest,
            "Native save checksum differs")
    receipt = head["last"]
    require(head["revision"] == 1 and head["balance"] == total and head["last_op"]["receipt"] == receipt
            and head["last_op"]["id"] == receipt["match_id"] == match and head["last_op"]["kind"] == "settle"
            and receipt["total"] == total and receipt["base"] == 40 and receipt["bonus"] == total-40
            and receipt["seal_success"] is (total == 100), "Saved ledger disagrees with the retried terminal reward")
    return {"待重试错误": failed_ack["code"], "原生重试控件": retry["path"], "尝试次数": 2, "正额到账笔数": 1,
            "余额": total, "修订号": 1, "本局号": match, "原生账户头校验": digest}


def exit_markers(host, stage, phase):
    done = one(host, "FAULT_PROBE_END", failures=0)
    request = one(host, "FAULT_SESSION_REQUEST", api="exit_game", seat=1, phase=phase, stage=stage)
    call = one(host, "FAULT_EXIT_CALL", api="exit_game", seat=1, stage=stage)
    ordered(done, request, call)
    require(int(request["counter_ns"])<int(call["counter_ns"]), "P1 exit call precedes its request")
    return request, call


def window_timeline(path, host, run, host_path, proof=None):
    timeline = json.loads(path.read_text(encoding="utf-8-sig"))
    request, call = exit_markers(host, "ending_session", "prepare")
    require(timeline["run"] == run and timeline["suite"] == "faultsave" and timeline["pid"]>0
            and timeline["creation_filetime"]>0 and timeline["log_file"]==host_path.name
            and abs(timeline["request_qpc_s"]-int(request["counter_ns"])/1e9) < .000001,
            "Verified window timeline does not match the isolated player, log or clock")
    one(host, "FAULT_EXIT_CAMP", phase="prepare", balance=40, revision=1, visible=1)
    before = timeline["before_cleanup"]
    require(timeline["private_job_cleanup_complete_qpc_s"] >= before["qpc_s"] >= int(call["counter_ns"])/1e9,
            "Incomplete pre/post-cleanup observation of the same process")
    samples = timeline["samples"]
    require(samples and samples[0]["label"]=="bound"
            and all(a["qpc_s"]<=b["qpc_s"] for a,b in zip(samples,samples[1:])), "Window samples out of order")
    main_hwnd = timeline.get("game_hwnd")
    dialogs, pictures = [],[]
    for sample in samples:
        for w in sample["windows"]:
            require(w["pid"]==timeline["pid"], "Window from another process in the solo timeline")
            if w.get("image"):
                image_path = path.parent/w["image"]
                require(Path(w["image"]).name==w["image"] and sha(image_path)==w["sha256"], "Invalid window image hash")
                with Image.open(image_path) as picture:
                    require(picture.format=="PNG" and min(picture.size)>0,"Invalid HWND capture")
                    picture.verify()
                pictures.append(w["image"])
            if w["class"]=="#32770" and w["owner"]==main_hwnd:
                dialogs.append((sample["qpc_s"],w))
    actions = [a for a in timeline["actions"] if a["posted"]]
    require(len({a["action"] for a in actions})==len(actions)
            and all(int(call["counter_ns"])/1e9 <= a["qpc_s"] <= before["qpc_s"] for a in actions),
            "Duplicate action or action outside the bound exit window")
    for action in actions:
        require(action["action"] in ("WM_CLOSE","BM_CLICK"), "Unknown window operation")
        if action["action"]=="WM_CLOSE":
            require(action["hwnd"]==action["parent"]==main_hwnd and action["title"]=="Y3", "Close targets wrong window")
        else:
            require(any(t<=action["qpc_s"] and dialog["hwnd"]==action["parent"] and any(
                c["hwnd"]==action["hwnd"] and c["title"]==action["title"] and c["id"] in (1,6) and c["enabled"]
                and c["pid"]==timeline["pid"] for c in dialog.get("controls", [])) for t,dialog in dialogs),
                "Confirmation is not a control of the verified game's dialog")
    expected = ("verified_window_close_before_cleanup" if any(a["action"]=="WM_CLOSE" for a in actions)
                else "confirmed_native_dialog_before_cleanup" if actions else "native_exit_observed_before_cleanup")
    if proof:
        require(not before["process_alive"] and proof["method"]==timeline["method"]==expected
                and proof["pid"]==timeline["pid"] and proof["creation_filetime"]==timeline["creation_filetime"]
                and timeline["exit_code_after_cleanup"]==timeline["exit_code"]==proof["exit_code"]==0
                and timeline["observed_exit_qpc_s"]==proof["observed_exit_qpc_s"]<=before["qpc_s"]
                and all(a["qpc_s"]<=proof["observed_exit_qpc_s"] for a in actions),"Exit origin or process identity differs")
    else:
        require(before["process_alive"] and "observed_exit_qpc_s" not in timeline and "exit_code_after_cleanup" in timeline,
                "Missing corroboration for a process still alive at the cleanup boundary")
    operations = [a["action"] for a in actions]
    return {"窗口": main_hwnd, "模态窗口数": len({w["hwnd"] for _,w in dialogs}), "窗口操作": actions,
            "标准关闭后点击原生确认": operations==["WM_CLOSE","BM_CLICK"],
            "退出调用后地图仍响应的秒数": [int(r["after"]) for r in events(host,"FAULT_EXIT_MAP_ALIVE")],
            "原生退出调用已返回地图脚本": bool(events(host,"FAULT_EXIT_API_RETURNED")),
            "末次可见性采样": samples[-1].get("game_window"),
            "主管回收前仍存活": before["process_alive"],"主管回收后原进程退出码": timeline["exit_code_after_cleanup"],
            "窗口截图": pictures, "时间线SHA256": sha(path)}


def explicit_session(host, run, suite, host_path, exit_receipt, stage, phase, expected_pid=None, window_file=None):
    path = exit_receipt or host_path.parent/"session-exit.json"
    proof = json.loads(path.read_text(encoding="utf-8-sig"))
    request, call = exit_markers(host, stage, phase)
    qpc = int(request["counter_ns"])/1e9
    call_qpc = int(call["counter_ns"])/1e9
    methods = {"native_exit_observed_before_cleanup"}
    if suite=="faultsave" and window_file:
        methods.update(("verified_window_close_before_cleanup","confirmed_native_dialog_before_cleanup"))
    require(proof.get("method") in methods and proof["run"] == run
            and proof["suite"] == suite and proof["seat"] == 1 and proof["log_file"] == host_path.name
            and proof["stage"] == stage and abs(call_qpc-proof["call_qpc_s"]) <= .000001
            and proof["pid"] > 0 and proof["creation_filetime"] > 0 and proof["exit_code"] == 0
            and (expected_pid is None or proof["pid"] == expected_pid)
            and abs(qpc-proof["request_qpc_s"]) <= .000001 and qpc <= call_qpc <= proof["observed_exit_qpc_s"],
            "The scoped native P1 exit receipt does not match the successful checks, exact client or request/exit order")
    for end in events(host, "FAULT_SESSION_END"):
        require(end["requested"] == "1" and end["ready"] == "1" and end["stage"] == stage,
                "Unexpected session termination before native P1 exit")
        ordered(request, end)
    labels = {"native_exit_observed_before_cleanup":"P1 调用原生退出，主管在清理前观察到客户端自行退出",
              "confirmed_native_dialog_before_cleanup":"通过本轮游戏的原生确认对话框后正常退出",
              "verified_window_close_before_cleanup":"向本轮游戏窗口发出标准关闭请求后正常退出"}
    result = {"方式": labels[proof["method"]], "退出码": proof["exit_code"],
            "P1进程": proof["pid"], "退出请求到进程退出秒": round(proof["observed_exit_qpc_s"]-qpc,3),
            "收到ET_GAME_END": bool(events(host, "FAULT_SESSION_END")), "外部回执SHA256": sha(path)}
    if window_file:
        result["窗口取证"] = window_timeline(window_file,host,run,host_path,proof)
        result["退出来源"] = proof["method"]
        if result["窗口取证"]["标准关闭后点击原生确认"]:
            result["方式"] = "主管向本轮窗口发出标准关闭请求，点击该窗口的原生退出确认，进程随后以退出码 0 结束"
    return result, request


def saved_result(host, run, total, storage, profile_path):
    require(storage is not None or profile_path is not None, "Supply a native account archive or an exported profile")
    profile = account_fields(run, storage) if storage else json.loads(profile_path.read_text(encoding="utf-8-sig"))
    ledger = settlement(host, run, total, profile)
    camp = case(host, "prepare_reload", roster=1, balance=total, revision=1)
    return ledger, profile, camp


def standalone(folder, storage, profile_path, captures, exit_receipt, save_only, window_file):
    paths = [p for p in folder.glob("*.log") if "[MIFA]" in p.read_text(encoding="utf-8-sig", errors="replace")]
    require(len(paths) == 1, "Need exactly one native game client log for the standalone faultsave run")
    host = read(paths[0])
    run = host[0]["run"]
    ready = one(host, "READY", round=1, players=1, roster=1)
    require(not events(host, "FAULT_PEER_ARMED") and not events(host, "FAULT_PROBE_ERROR") and
            {r["client"] for r in host} == {"1"}, "Unexpected peer or fixture error")
    ledger, profile, camp = saved_result(host, run, 40, storage, profile_path)
    if window_file is None and events(host, "FAULT_EXIT_CAMP"):
        window_file = folder/"exit-window"/"timeline.json"
    if save_only and exit_receipt is None and not (folder/"session-exit.json").exists():
        request, call = exit_markers(host, "ending_session", "prepare")
        outcome = "写档通过，单端自行退出未获证实"
        ended = {"结果": "未验证", "退出请求": request["api"], "退出调用": call["api"],
                 "说明": "已记录本地原生退出调用，未取到该单端进程在主管清理前自行退出的回执。"}
        if window_file:
            ended["窗口取证"] = window_timeline(window_file, host, run, paths[0])
            ended["结果"] = "主管开始收回时原进程仍存活，收回完毕后已退出"
    else:
        ended, request = explicit_session(host, run, "faultsave", paths[0], exit_receipt, "ending_session", "prepare",
                                          window_file=window_file)
        outcome = ("写档通过，标准窗口关闭后正常退出" if ended.get("退出来源")=="verified_window_close_before_cleanup" else "通过")
    ordered(camp, request)
    labels = [(1,"retry"),(1,"saved")]
    if window_file:
        labels.append((1,"camp"))
        labels.extend((1,"after"+r["after"]) for r in events(host,"FAULT_EXIT_MAP_ALIVE"))
    report = {"任务": "T15-05", "范围": "占位版单端独立写档复测", "场景": "faultsave", "结果": outcome, "写档结果": "通过",
              "运行编号": run, "原生会话": ready["session"], "存档": ledger, "会话结束": ended,
              "原始证据SHA256": {paths[0].name: sha(paths[0])},
              "原生截图SHA256": images(captures, "faultsave", run, labels)}
    return report, profile


def audit(suite, folder, receipt_path, storage, profile_path, captures, diagnose=False, exit_receipt=None, save_only=False,
          window_file=None):
    if suite == "faultsave":
        require(not diagnose, "Standalone storage has no interrupted peer to diagnose")
        return standalone(folder, storage, profile_path, captures, exit_receipt, save_only, window_file)
    require(not save_only, "The separate storage check requires a standalone faultsave run")
    receipt = json.loads(receipt_path.read_text(encoding="utf-8-sig"))
    run = receipt["run"]
    require(re.fullmatch("[0-9a-f]{32}", run) and receipt["suite"] == suite and receipt["peer"] == 2
            and receipt["stopped"] is True and receipt["exit_code"] == 65
            and receipt["method"] == "terminate_verified_job_member" and receipt["creation_filetime"] > 0
            and len({receipt["pid"], receipt["survivor_pid"]}) == 2 and min(receipt["pid"], receipt["survivor_pid"],
                receipt["job_root_pid"]) > 0 and receipt["pid"] != receipt["job_root_pid"], "Wrong interruption receipt")
    names = [receipt["armed_logs"][str(i)] for i in (1, 2)]
    require(all(n == Path(n).name and n.endswith(".log") for n in names) and len(set(names)) == 2,
            "Expected two distinct local client logs named by the supervisor")
    paths = [folder/n for n in names]
    host, peer = [read(path) for path in paths]
    for seat, rows in enumerate((host, peer), 1):
        require({r["client"] for r in rows} == {str(seat)} and {r["run"] for r in rows} == {run}, "Mixed run/owner")
        if not diagnose:
            require(not events(rows, "FAULT_PROBE_ERROR") and not events(rows, "FAULT_PROBE_PROBE_ERROR"), "Lua fixture failed")
    session, tokens, armed, applied = session_arm(host, suite, allow_host_timeout=True)
    peer_session, peer_tokens, peer_armed, peer_applied = session_arm(peer, suite)
    require((session, tokens) == (peer_session, peer_tokens) and all(armed[k] == peer_armed[k] for k in ("batch", "tick"))
            and all(applied[k] == peer_applied[k] for k in ("reward", "option", "clock")),
            "The clients disagree before interruption")
    require(not events(peer, "FAULT_END") and not events(peer, "TRAINING_LOCK"), "P2 continued through terminal state")
    batch = armed["batch"]
    require(receipt["batch"] == batch and max(int(armed["counter_ns"]), int(peer_armed["counter_ns"]))/1e9
            <= receipt["requested_qpc_s"] <= receipt["stopped_qpc_s"], "Wrong batch or peer interruption timing")
    base = {"任务": "T15-05", "范围": "占位版双端", "场景": suite, "结果": "通过", "运行编号": run, "原生会话": session,
            "断开方式": receipt["method"], "P2进程": receipt["pid"], "P1进程": receipt["survivor_pid"],
            "等待批次": batch, "等待拍": int(armed["frozen"]),
            "原始证据SHA256": {p.name: sha(p) for p in (*paths, receipt_path)}}
    opening = one(host, "CHOICE_OPEN", batch=batch)
    peer_opening = one(peer, "CHOICE_OPEN", batch=batch)
    if diagnose:
        samples = [r for r in events(host, "FAULT_PEER_STATUS")
                   if int(r["counter_ns"])/1e9 >= receipt["stopped_qpc_s"]]
        require(samples and not events(host, "FAULT_END", failures=0), "No incomplete native waiting case to diagnose")
        ticks = [r.get("choice_ticks_left") for r in samples]
        span = (int(samples[-1]["counter_ns"])-int(samples[0]["counter_ns"]))/1e9
        closed = bool(events(host, "CHOICE_CLOSE", batch=batch))
        departures = [r["reason"] for r in events(host, "HERO_LEFT", player=2)]
        ended = bool(events(host, "FAULT_SESSION_END"))
        flat = (span >= 20 and all(t is not None for t in ticks) and len(set(ticks)) == 1 and int(ticks[0])>0
                and all(r["tick_now"] == armed["frozen"] and r["paused"] == "1" for r in samples)
                and not closed and not departures and not ended)
        base.update({"结果": "未通过", "诊断": "观测期间选卡逻辑拍与战斗拍均未推进" if flat else "仅记实测，未确证锁步停滞",
                     "选卡期限拍数": int(opening["deadline"])-int(opening["clock"]), "等待采样": [
                         {k:r[k] for k in ("after","p1","p2","tick_now","paused","choice_ticks_left","counter_ns") if k in r}
                         for r in samples], "关闭批次": closed, "P2离席通知": departures, "会话原生结束": ended,
                     "P2实际获卡次数": len(events(host, "CHOICE_APPLIED", batch=batch, player=2)),
                     "场景错误": [r.get("detail") for r in events(host, "FAULT_PROBE_ERROR")],
                     "原生截图SHA256": images(captures, suite, run, ((1,"wait"),(2,"wait")))})
        return base, None
    require(all(int(r["deadline"])-int(r["clock"]) == 400 for r in (opening, peer_opening)),
            "Expected both clients to keep the production 20-second (400-tick) choice deadline")
    peer_awards = events(host, "CHOICE_APPLIED", batch=batch, player=2)
    base["P2实际获卡次数"] = len(peer_awards)
    if events(host, "FAULT_SESSION_REQUEST", stage="ending_after_timeout"):
        chosen = one(host, "CHOICE_APPLIED", batch=batch, player=2, origin="timeout")
        closed = one(host, "CHOICE_CLOSE", batch=batch)
        require(int(chosen["clock"]) == int(closed["clock"]) == int(opening["deadline"]),
                "P2's choice was not resolved at the ordinary production deadline")
        check_peer = case(host, "peer_timeout_replay", batch=batch, reward=chosen["reward"],
                          option=chosen["option"], status="already_submitted")
        require(int(check_peer["award_counter_ns"])/1e9 >= receipt["stopped_qpc_s"],
                "The choice timeout preceded the confirmed P2 process exit")
        resumed = case(host, "survivor_resumed", reason="production_choice_timeout", frozen=armed["frozen"])
        require(int(resumed["resumed"])>int(armed["frozen"]), "Battle did not advance after the timeout")
        duplicate = case(host, "card_duplicate", batch=batch, reward=applied["reward"],
                         option=applied["option"], status="already_submitted")
        ended, request = explicit_session(host, run, suite, paths[0], exit_receipt, "ending_after_timeout", "battle",
                                          receipt["survivor_pid"])
        ordered(armed, chosen, closed, check_peer, resumed, duplicate, request)
        base.update({"断开结果": "正式选卡超时规则关闭等待后继续战斗", "P2实获选项": chosen["option"],
                     "P2重提": check_peer["status"], "恢复时P2原生席位状态": int(check_peer["p2_state"]),
                     "P2离席通知": [r.get("reason") for r in events(host, "HERO_LEFT", player=2)],
                     "选卡期限拍数": 400, "恢复拍": int(resumed["resumed"]), "会话结束": ended,
                     "结算复测": "单独核验",
                     "原生截图SHA256": images(captures, suite, run, ((1,"wait"),(2,"wait")))})
        return base, None
    if events(host, "FAULT_END", suite=suite, failures=0, reason="native_room_ended"):
        status = one(host, "FAULT_END", suite=suite, failures=0, reason="native_room_ended")
        ended = one(host, "FAULT_SESSION_END", requested=0, stage=status["stage"])
        ordered(armed, ended, status)
        if peer_awards:
            require(peer_awards[0].get("clock") == opening["deadline"], "P2 timeout order or deadline is invalid")
            ordered(armed, peer_awards[0], ended)
        require(not events(host, "FAULT_SESSION_REQUEST") and status["stage"] in ("waiting_peer","settling")
                and receipt["requested_qpc_s"] <= int(ended["counter_ns"])/1e9,
                "Room termination must follow the supervisor's interruption and be unsolicited")
        base.update({"断开结果": "房间原生结束", "会话结束原生事件": "ET_GAME_END", "结算复测": "单独核验",
                     "原生截图SHA256": images(captures, suite, run, ((1,"wait"),(2,"wait")))})
        return base, None
    departure = one(host, "HERO_LEFT", player=2)
    require(departure["reason"] in ("native_disconnect", "native_leave"), "Missing native Y3 notification")
    seen = one(host, "FAULT_NATIVE_LEAVE", seat=2, reason=departure["reason"])
    require(int(seen["counter_ns"])/1e9 >= receipt["requested_qpc_s"], "Y3 leave notification precedes interruption")
    require(not peer_awards, "Departed P2 received an award in the native-leave branch")
    removed = one(host, "CHOICE_LEFT", player=2, batch=batch)
    closed = one(host, "CHOICE_CLOSE", batch=batch)
    resumed = case(host, "survivor_resumed", reason=departure["reason"])
    require(int(resumed["resumed"]) > int(armed["frozen"]) and int(closed["clock"]) <
            int(one(host, "CHOICE_OPEN", batch=batch)["deadline"]), "No prompt resume before the choice timed out")
    ordered(armed, removed, closed, resumed)
    ordered(armed, departure, resumed)
    duplicate = case(host, "card_duplicate", batch=batch, reward=applied["reward"],
                     option=applied["option"], status="already_submitted")
    total = 100 if suite == "dropevent" else 40
    ledger, profile, camp = saved_result(host, run, total, storage, profile_path)
    ended, request = explicit_session(host, run, suite, paths[0], exit_receipt, "ending_session", "prepare",
                                      receipt["survivor_pid"])
    ordered(resumed, duplicate, camp, request)
    base.update({"断开结果": "移除离线席位后继续", "存活端收到的引擎事件": departure["reason"],
                 "恢复拍": int(resumed["resumed"]), "会话结束": ended, "存档": ledger,
                 "原生截图SHA256": images(captures, suite, run, ((1,"wait"),(2,"wait"),(1,"retry"),(1,"saved")))})
    return base, profile


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("dropchoice", "dropevent", "faultsave"))
    parser.add_argument("logs", type=Path, help="Folder containing the two original client logs")
    parser.add_argument("--receipt", type=Path, help="Defaults to peer-interruption.json in the supplied folder")
    parser.add_argument("--exit-receipt", type=Path, help="Defaults to session-exit.json for explicit P1 exits")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--storage", type=Path)
    group.add_argument("--profile", type=Path)
    parser.add_argument("--captures", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--export-profile", type=Path)
    parser.add_argument("--diagnose-wait", action="store_true", help="Summarize an incomplete wait after real P2 loss")
    parser.add_argument("--save-only", action="store_true", help="Check the independent solo ledger while reporting a missing exit receipt as unverified")
    parser.add_argument("--exit-window", type=Path, help="Solo probe's exit-window/timeline.json and sibling PNGs")
    args = parser.parse_args()
    try:
        report, saved = audit(args.suite, args.logs, args.receipt or args.logs/"peer-interruption.json",
                              args.storage, args.profile, args.captures, args.diagnose_wait, args.exit_receipt, args.save_only,
                              args.exit_window)
        if args.export_profile and saved is not None:
            write_json(args.export_profile, saved)
        if args.out:
            write_json(args.out, report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        parser.exit(1, f"FAIL: {exc}\n")
