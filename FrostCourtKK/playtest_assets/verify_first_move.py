"""Cross-check both native owners, the Windows click and the subsequent fresh-room account load."""
import json

from click_input_pair import native
from verify_input_pair import one, rows_of


def verify(writer, reader):
    if reader.name == writer.name:
        raise ValueError("Expected different native processes in two distinct rooms")
    receipt = json.loads((writer / "window_input.json").read_text(encoding="utf-8"))
    action, = receipt["clicks"]
    if (receipt["run"] != writer.name or receipt["method"] != "win32_sendinput" or
            action["seat"] != 1 or action["button"] != "right" or not action["success"] or
            action["down"]["accepted"] != 1 or action["up"]["accepted"] != 1 or
            action["window_id"] != action["foreground"] or action["window_id"] != action["hit_root"]):
        raise ValueError("Missing matching P1 window identity and right-button edges")
    evidence = []
    for folder, phase in ((writer, "write"), (reader, "read")):
        for seat in (1, 2):
            log, = folder.glob(f"lua_player{seat:02d}_*.log")
            rows = native(log, seat, folder.name)
            one(rows, "GUIDE_OPEN", phase=phase, profile="T"+writer.name)
            one(rows, "FIRSTGUIDE_END", owners=2, failures=0)
            if any(int(r["mask"]) for r in rows_of(rows, "INPUT") + rows_of(rows, "INPUT_TURN")):
                raise ValueError(f"Keyboard movement in {phase} P{seat}")
            if rows_of(rows,"ACCOUNT_SAVE_ERROR"):
                raise ValueError(f"Native account storage error in {phase} P{seat}")
            completed = int(phase == "read" and seat == 1)
            loaded = one(rows, "GUIDE_LOAD", seat=seat, completed=completed)
            stages = ("before", "after") if phase == "write" else ("reopened",)
            states = []
            for stage in stages:
                completed = int(seat == 1 and stage != "before")
                states.append(one(rows, "GUIDE_STATE", seat=seat, stage=stage,
                                  completed=completed, visible=1-completed))
            distance = float(one(rows, "FIRSTGUIDE_CASE", name=f"distance_P{seat}", seat=seat, **{"pass": 1})["distance"])
            if (distance > .1) != (phase == "write" and seat == 1):
                raise ValueError(f"Unexpected hero displacement in {phase} P{seat}: {distance}")
            detail = dict(phase=phase, seat=seat, log=log.name, loaded=loaded, hud=states, distance=distance)
            done = rows_of(rows, "FIRST_MOVE_DONE")
            clicks = rows_of(rows, "GUIDE_POINTER")
            if phase == "write":
                if len(done) != 1 or done[0].get("player") != "1" or done[0].get("input") != "mouse":
                    raise ValueError(f"Expected one synchronized first move by P1's mouse, seen by P{seat}")
                detail["save"] = one(rows, "ACCOUNT_OPERATION", seat=1, action="first_move", status="submitted")
                if seat == 1:
                    if len(clicks) != 1 or action["native_receipt"]["line"] != clicks[0]["line"]:
                        raise ValueError("The Windows click did not produce exactly one matching native pointer receipt")
                    pointer = one(rows, "GUIDE_POINTER", seat=1, stage="ground", ground=1)
                    if pointer["swallowed"] not in ("false", "nil", "0"):
                        raise ValueError("The GUI consumed the P1 click")
                    orders = rows_of(rows, "GUIDE_ORDER", seat=1, stage="ground")
                    if not any(all(abs(float(order[k])-float(pointer[k])) <= 1.01 for k in ("world_x","world_y"))
                               for order in orders):
                        raise ValueError("No movement order to the clicked world position")
                    detail.update(click=pointer, orders=orders)
                elif clicks:
                    raise ValueError("P2 received a pointer input")
            elif done or clicks or rows_of(rows, "GUIDE_ORDER") or rows_of(rows, "ACCOUNT_OPERATION", action="first_move"):
                raise ValueError(f"Reader P{seat} observed movement or a new completion write")
            evidence.append(detail)
    return dict(windows_click=action, rooms=evidence)
