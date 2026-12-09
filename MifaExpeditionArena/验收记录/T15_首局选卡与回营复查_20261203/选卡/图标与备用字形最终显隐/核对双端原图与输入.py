"""Recheck the J card view with actual two-seat captures and accepted inputs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import sys

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parents[1]
PROJECT = EVIDENCE.parents[1]
BASE_ID = "ecf9d58d94044d0285515631c2a76490"
BASE_IMAGES = HERE.parent / ("双端六图_" + BASE_ID)
sys.path.insert(0, str(PROJECT / "playtest_assets"))
sys.path.insert(0, str(PROJECT / "验收记录/T15_四人连续长压_20261202/三选一卡面底色"))
import compare_images as visual
import verify_cardinal
import verify_input_pair


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def copy(source, dest):
    target = dest / source.name
    if not target.exists():
        shutil.copy2(source, target)
    if digest(source) != digest(target):
        raise ValueError(f"Archived file differs: {source.name}")
    return target


def real_offers(log, run):
    parsed = []
    for line in log.read_text(encoding="utf-8-sig").splitlines():
        if " event=CHOICE_OFFER " in line:
            fields = dict(re.findall(r"(\w+)=([^\s]+)", line))
            assert fields["run"] == run
            parsed.append({k: fields[k] for k in ("batch", "player", "kind", "options")})
    assert parsed
    return parsed


def check_cardinal(room, dest, captures):
    result = verify_cardinal.verify(room, 2)
    if result != json.loads((room / "cardinal_results.json").read_text(encoding="utf-8-sig")):
        raise ValueError("Independent card verification differs")
    for name in ("cardinal_results.json", "cleanup.json", "playtest-supervisor.log"):
        copy(room / name, dest)
    baseline = json.loads((BASE_IMAGES / "同卡顺序.json").read_text(encoding="utf8"))["offers"]
    for seat in (1, 2):
        log = room / f"lua_player0{seat}_test_account{seat}.log"
        assert real_offers(log, room.name) == baseline
        copy(log, dest)
    save(dest / "同卡顺序.json", {"baseline": BASE_ID, "candidate": room.name, "offers": baseline})
    regions = []
    for seat in (1, 2):
        for case in visual.CASES:
            suffix = f"_p{seat}_{case}.png"
            old = BASE_IMAGES / ("cardinal_" + BASE_ID + suffix)
            new = copy(captures / ("cardinal_" + room.name + suffix), dest)
            row = visual.compare(visual.read_image(old), visual.read_image(new))
            row.update(seat=seat, case=case, original=old.name, candidate=new.name,
                       original_sha256=digest(old), candidate_sha256=digest(new))
            regions.append(row)
    save(dest / "逐像素区域.json", regions)
    ink = [item for r in regions for item in r["text"].values()]
    boxes = [item for r in regions for item in r["rectangles"].values()]
    edges = [item for r in regions for item in r["button_rims"].values()]
    icons = [item for r in regions for item in r["icons"]]
    pct = lambda n, items: f"{sum(map(n,items))}/{len(items)}"
    note = (
        f"# 卡面最终显隐的双端实图\n\n两席各通过 {result['cases_per_client']} 项检查，"
        f"{result['compared_events']} 条关键原生事件逐项相同。两份日志的 {len(baseline)} 个实际选项批次、牌序与已验收底版相符。"
        "[双席玩法回执](cardinal_results.json) · [同卡次序](同卡顺序.json)\n\n"
        f"六张原图的文字核心逐像素一致 {pct(lambda x: x['same_position_dice']==1,ink)} 处，"
        f"板底、卡底与色线边界一致 {pct(lambda x: x['old']['visible_box']==x['new']['visible_box'],boxes)} 处。"
        f"按钮亮边通过 {pct(lambda x: not x['review'],edges)} 处。图标核心采样全部在 4/255 以内的有 "
        f"{pct(lambda x: x['fraction_within_4']==1,icons)} 枚。"
        "[逐区域原值及截图指纹](逐像素区域.json) · [退出回执](cleanup.json)\n"
    )
    for seat in (1, 2):
        images = [f"[{title}](cardinal_{room.name}_p{seat}_{case}.png)"
                  for case,title in zip(visual.CASES, ("三级卡","刻印","五级卡"))]
        note += f"\nP{seat} 原件　" + " · ".join(images + [f"[本席日志](lua_player0{seat}_test_account{seat}.log)"]) + "\n"
    (dest / "双端卡面显示.md").write_text(note, encoding="utf8")
    print(note)


def check_input(room, dest, captures):
    result = verify_input_pair.verify(room, room / "window_input.json", captures)
    assert result["status"] == "通过" and result["run"] == room.name
    save(dest / "checks.json", result)
    for name in ("window_input.json", "window-input-supervisor.log", "window-input-driver.log"):
        copy(room / name, dest)
    for name, data in result["captures"]["images"].items():
        asset = copy(captures / name, dest)
        assert digest(asset) == data["sha256"]
    rows = []
    base_input = "e4c2f66c5a214b15aeac1f8bd17bfa03"
    baseline = HERE.parent / ("双端Windows实点_" + base_input)
    glyphs = []
    for seat in ("P1", "P2"):
        data = result["clients"][seat][seat]["choice"]
        rows.append(f"| {seat} | {data['option']} | {data['move_commands']} | {data['after_samples']} | {data['post_click_ticks']} | {data['position_diameter_cm']} |")
        number = seat[-1]
        name = f"lua_player0{number}_test_account{number}.log"
        offers = real_offers(room/name, room.name)
        assert offers == real_offers(room.parent/base_input/name, base_input)
        copy(room/name, dest)
        assert all(w["batch"]=="r1.level2" and w["options"]=="UG_006,UG_007,UG_008" for w in offers)
        before = visual.read_image(baseline/f"inpair_{base_input}_{seat.lower()}_card_open.png")
        after = visual.read_image(dest/f"inpair_{room.name}_{seat.lower()}_card_open.png")
        for index, (x, tint) in enumerate(zip(visual.CENTERS, ((245,174,112),(119,224,198),(167,192,251)))):
            old = before[325:349, x-54:x-29]
            new = after[325:349, x-54:x-29]
            ref, candidate = visual.near(old, tint, 24), visual.near(new, tint, 24)
            assert ref.sum() >= 10
            glyphs.append(dict(seat=seat, option=("UG_006","UG_007","UG_008")[index],
                               glyph=("◆","◎","»")[index], roi=[x-54,325,x-29,349],
                               baseline_ink=int(ref.sum()), candidate_ink=int(candidate.sum()),
                               different_mask_pixels=int((ref!=candidate).sum()),
                               max_ink_channel_delta=int(abs(old[ref | candidate]-new[ref | candidate]).max())))
    save(dest/"二级卡三个备用字形.json", dict(baseline=base_input, candidate=room.name, regions=glyphs))
    matching = sum(x["different_mask_pixels"]==0 and x["max_ink_channel_delta"]<=4 for x in glyphs)
    note = "\n".join(["# 卡面最终显隐的双端真实点击", "",
        "两席分别接收真实 Windows 左键输入。核验器按本地座位核对卡片下发、确认、移动指令及点击后的连续坐标。", "",
        "| 席位 | 实际确认卡片 | 新移动指令 | 点击后坐标样本 | 跨越逻辑拍 | 位置直径 cm |",
        "|---|---|---:|---:|---:|---:|", *rows, "",
        f"同一组二级升级卡的三个备用字形 ◆、◎、» 在两席原图上，{matching}/{len(glyphs)} 处笔画位置相同且各通道相差不超过 4/255。"
        "[字形坐标与像素](二级卡三个备用字形.json)", "",
        f"停步、斜移和贴墙核验通过，{len(result['captures']['images'])} 份原生截图已逐件复核。"
        "[实际输入](window_input.json) · [逐项实测](checks.json) · [监督器退出](window-input-supervisor.log)", ""])
    for seat in (1, 2):
        note += (f"\nP{seat} 原件　[点前](inpair_{room.name}_p{seat}_card_open.png) · "
                 f"[点后](inpair_{room.name}_p{seat}_card_after.png) · [本席日志](lua_player0{seat}_test_account{seat}.log)\n")
    note += "\n[本次成功进图前的四次启动及空点击回执](../选卡/图标与备用字形最终显隐/双端实点启动记录.md)\n"
    (dest / "双端真实点击.md").write_text(note, encoding="utf8")
    print(note)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["cardinal", "inpair"])
    parser.add_argument("room")
    parser.add_argument("--captures", required=True, type=Path)
    args = parser.parse_args()
    assert re.fullmatch(r"[a-f0-9]{32}", args.room)
    directory = PROJECT / "maps/EntryMap/script/.log" / args.room
    output = EVIDENCE / args.room
    output.mkdir(exist_ok=True)
    log_name = "playtest-supervisor.log" if args.mode == "cardinal" else "window-input-supervisor.log"
    log_text = (directory / log_name).read_text(encoding="utf-8-sig")
    assert "Playtest cleanup verified: 0 processes" in log_text and "Supervised playtest passed." in log_text
    (check_cardinal if args.mode == "cardinal" else check_input)(directory, output, args.captures)
