"""Check a relocated FBX package and deliberately broken copies without touching the source."""
import json
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "playtest_assets"))
from check_hero_delivery import check_delivery, digest


def run():
    source = HERE / "导入校准件"
    original = {p.name: digest(p) for p in source.iterdir() if p.is_file()}
    results = []
    cases = [
        ("异目录完整包", None, "", ""),
        ("贴图缺失", "file", "gauge_base.png", "包内找不到文件"),
        ("轮廓预览缺失", "file", "校准件正侧视.png", "包内找不到文件"),
        ("模型缺失", "file", "CH001_ImportGauge.fbx", "未找到可自动检查的模型"),
        ("施法片段名写错", ["动作", "施法", "片段"], "MissingTake", "未找到有关键帧的动作"),
        ("施法挂点写错", ["挂点", "释放", "节点"], "MissingSocket", "释放挂点节点不存在"),
        ("时长误填为帧数", ["动作", "移动", "时长秒"], 24, "移动时长不符"),
        ("释放超过片段末帧", ["动作", "施法", "释放秒"], 1.5, "施法释放时刻超出片段"),
        ("死亡误填为循环", ["动作", "死亡", "循环"], True, "死亡循环标记不符"),
        ("同一片段误填两次", ["动作", "移动", "片段"], "Gauge_Idle", "移动重复使用已分配动作"),
        ("预览引用包外", ["预览"], "../outside.png", "包内找不到文件"),
    ]
    with tempfile.TemporaryDirectory(prefix="mifa-check-role-") as temporary:
        work = Path(temporary)
        shutil.copyfile(source / "校准件正侧视.png", work / "outside.png")
        for index, (case, edit, value, error) in enumerate(cases):
            package = work / str(index)
            shutil.copytree(source, package)
            if edit == "file":
                (package / value).unlink()
            elif edit is not None:
                config = package / "交付参数.json"
                settings = json.loads(config.read_text("utf8"))
                group = settings
                for key in edit[:-1]:
                    group = group[key]
                group[edit[-1]] = value
                config.write_text(json.dumps(settings, ensure_ascii=False), "utf8")
            result = check_delivery(package)
            assert result["ready"] == (not error), (case, result)
            if error:
                assert any(error in message for message in result["issues"]), (case, result)
            results.append(dict(case=case, result="通过", accepted=result["ready"], messages=result["issues"]))
    assert original == {p.name: digest(p) for p in source.iterdir() if p.is_file()}
    return dict(cases=results, source_sha256=original)


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
