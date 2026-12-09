"""重读原房两席日志并在当前工程串行运行同一组术式的战斗测试。"""
import argparse
import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PROJECT = next(p for p in HERE.parents if (p / "header.project").is_file())
ARCHIVE = PROJECT / "验收记录"
ASSETS = PROJECT / "playtest_assets"
RUNNER = ARCHIVE / "T16-02_贯烛矢穿透与构筑_20261130/离线复跑/run_lua54.py"
CASES = [
    (9, "SP_004", "wings", "1b1369ce51c247a783e241cd4c960dc6", "test_wings_edges_offline"),
    (10, "SP_005", "stepmark", "8ece3f654ed24a1d9f3801aa4dec2ea6", "test_march_mark_edges_offline"),
    (11, "SP_006", "cardinal", "4d969acd7ced476cae242a0db9bc5e89", "test_cardinal_imprint_offline"),
    (13, "SP_008", "falling", "c284efb68e7f436690b556a9e83f864b", "test_falling_edges_offline"),
    (16, "SP_011", "piercing", "effceaaf4c7d4cc39e3022cbf91fd3b3", "test_piercing_missile_offline"),
    (17, "SP_012", "returnblade", "ad61451efc33491da4d942a05cd38e39", "test_returnblade_edges_offline"),
    (21, "SP_016", "scepter", "ed618d6b57d74b08ad3fb43bf10985b1", "test_scepter_edges_offline"),
    (22, "SP_017", "slam", "9365e094607b46d3b50cd1efc91e80ac", "test_slam_edges_offline"),
    (24, "SP_019", "barrage", "915441d4cf9e4749a9d2e60c0b3de95a", "test_barrage_edges_offline"),
    (25, "SP_020", "scythe", "178b4cbd72c94d148b314033c4a53ecd", "test_scythe_edges_offline"),
    (26, "SP_021", "swipe", "734e06a2dcc3477ab3c75c66af997c0f", "test_swipe_edges_offline"),
    (28, "SP_023", "dice", "e7a1a3d212ec4b2c96a9b3cfbfe56768", "test_dice_edges_offline"),
    (29, "SP_024", "tremor", "e71a2ce902cf406b8d885e71c6762dd2", "test_tremor_edges_offline"),
]

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run_lua(dll, suite, path=None):
    command = [sys.executable, "-B", "-X", "utf8", str(RUNNER), str(PROJECT), suite, str(dll)]
    if path is not None:
        command.extend(["--external", str(path)])
    result = subprocess.run(command, cwd=PROJECT, capture_output=True, encoding="utf8", errors="replace")
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)
    return result.stdout.splitlines()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dll", type=Path, help="本机 Y3 Engine/Binaries/Win64/lua54.dll")
    dll = parser.parse_args().dll.resolve()
    records = {}
    sys.path.insert(0, str(ASSETS))
    for row, spell, engine, room_id, suite in CASES:
        room, = ARCHIVE.glob("T16*/**/" + room_id)
        verifier = importlib.import_module("verify_" + engine)
        result = verifier.verify(room, 2)
        logs = sorted(room.glob("lua_player*.log"))
        assert len(logs) == 2
        records[spell] = {
            "sheet_row": row, "native_room": room.relative_to(PROJECT).as_posix(),
            "native_logs_sha256": {p.name: sha(p) for p in logs},
            "native_replay": result, "current_test": suite,
            "test_sha256": sha(ASSETS / (suite + ".lua")),
            "native_verifier_sha256": sha(Path(verifier.__file__)),
            "current_result": run_lua(dll, suite),
        }
        print(row, spell, room_id, "OK", flush=True)
    report = {
        "lua_dll_sha256": sha(dll),
        "current_combat_version": {p.name: sha(p) for p in sorted((PROJECT / "maps/EntryMap/script").glob("mifa_*.lua"))
            if p.stem.removeprefix("mifa_") in {c[2] for c in CASES} | {
                "combat", "spell_build", "build_config_loader", "build_config_data", "build_card_rules",
                "progression", "projectiles", "areas", "damage", "combat_effects"}},
        "earned_expanded_choices": run_lua(dll, "acquire", HERE / "扩展领卡.lua"),
        "extra": run_lua(dll, "extra", HERE / "近远靶与掷命方.lua"),
        "spells": records,
    }
    (HERE / "双端原件与当前战斗复跑.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")

if __name__ == "__main__":
    main()
