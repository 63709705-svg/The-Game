"""从每席原始 Lua 日志逐一重建两类关键声音的战斗上下文。"""
import json
import re
import sys
from pathlib import Path


def read_seat(log):
    events = []
    for line in log.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        if "[MIFA] " in line:
            events.append(dict(re.findall(r"(\w+)=([^\s]+)", line.split("[MIFA] ", 1)[1])))
    def select(event_type, **conditions):
        return [e for e in events if e.get("event") == event_type and
                all(e.get(k) == v for k, v in conditions.items())]
    def only(event_type, **conditions):
        entries = select(event_type, **conditions)
        assert len(entries) == 1, (event_type, conditions, len(entries), log)
        return entries[0]

    end = only("ART_TEST_END")
    assert end["cases"] == "53" and end["failures"] == "0" and end["owners"] == "4"
    down = only("ART_AUDIO_STATE", phase="before_down")
    assert down["density"] == "full" and down["areas"] == "4"
    rescue = only("FEEDBACK_AUDIO", kind="rescue_wait")
    volley = only("FEEDBACK_AUDIO", kind="barrage", token="r1.boss.1")
    started = only("RESCUE_START", player="4", life="2")
    assert started["tick"] == rescue["tick"] and started["helpers"] == "3"
    points = {}
    for label, cue, key in [("救援开始", rescue, "134299897"), ("首轮齐射", volley, "134299890")]:
        assert cue["sound"] == key and cue["native"] == "1" and cue["path"] == "2d"
        tick = int(cue["tick"])
        clock = only("ART_AUDIO_CLOCK", source_event="FEEDBACK_AUDIO", token=cue["token"], kind=cue["kind"])
        areas = [e for e in select("AREA_END", spell="SP_013", round="1")
                 if int(e["began"]) <= tick < int(e["tick"])]
        owners = sorted({int(a["source"]) for a in areas})
        assert owners == [1, 2, 3, 4], (label, tick, owners)
        points[label] = {"逻辑拍":tick, "声音对象":int(key), "实例令牌":cue["token"],
                         "播放路径":cue["path"], "本地QPC纳秒":int(clock["audio_qpc_ns"]),
                         "生效中的蚀光涡":len(areas), "涡来源席位":owners}
    assert int(down["tick"]) <= int(rescue["tick"]) <= int(down["tick"])+2
    points["救援开始"]["同拍开始救援的队友人数"] = int(started["helpers"])
    stops = select("ART_AUDIO_CLOCK", source_event="FEEDBACK_STOP", kind="rescue_wait",
                   reason="finished", token=rescue["token"])
    if stops:
        assert len(stops) == 1
        began_ns = points["救援开始"]["本地QPC纳秒"]
        stopped_ns = int(stops[0]["audio_qpc_ns"])
        points["救援开始"]["自然退役回执距播放回执毫秒"] = round((stopped_ns-began_ns)/1e6,3)
        background = [int(e["audio_qpc_ns"]) for e in select("ART_AUDIO_CLOCK", source_event="FEEDBACK_AUDIO")
                      if e.get("bus") in {"ordinary","loop"} and int(e["audio_qpc_ns"])>began_ns]
        assert background and min(background)>=stopped_ns
        points["救援开始"]["首次背景声重入毫秒"] = round((min(background)-began_ns)/1e6,3)
    warns = select("BOSS_WARN", kind="barrage", group="1")
    shots = select("BOSS_FIRE", kind="barrage", group="1")
    assert len(warns) == len(shots) == 3
    assert all(int(x["at"]) == int(volley["tick"]) for x in warns)
    assert all(int(x["fired"]) == int(volley["tick"])+28 for x in shots)
    only("ART_TEST_CASE", name="art_boss_danger_in_full", **{"pass":"1"})
    layers = select("ART_FAN_LAYERS", label="danger_mix")
    if layers:
        assert len(layers)==1 and layers[0]["density"]=="full"
        points["首轮齐射"]["当拍画面内统计"] = {k:int(layers[0][k]) for k in ("areas","player_shots")}
    return {"房间":end["run"], "席位":int(end["client"]), "通过项":int(end["cases"]), "事件":points}


def main():
    folder = Path(sys.argv[1])
    results = [read_seat(p) for p in sorted(folder.glob("lua_player*.log"))]
    assert [s["席位"] for s in results] == [1,2,3,4]
    assert len({s["房间"] for s in results}) == 1
    for label in ("救援开始","首轮齐射"):
        assert len({s["事件"][label]["实例令牌"] for s in results}) == 1
    out = folder / "四席事件与负载.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    print(folder.name, "四席各53/53；两类事件均由四席蚀光涡覆盖")

if __name__ == "__main__":
    main()

