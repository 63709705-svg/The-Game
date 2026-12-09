"""Issue one-use, per-seat editor options for a single supervised Y3 room."""
from contextlib import contextmanager
from pathlib import Path
import re
import time
from uuid import uuid4


@contextmanager
def room_access(folder, players, command):
    folder = Path(folder)
    indexes = [i for i, part in enumerate(command) if part.startswith("--python-args=")]
    if len(indexes) != 1 or not 1 <= players <= 4 or not re.fullmatch(r"[0-9a-f]{32}", folder.name):
        raise ValueError("Invalid supervised editor room")
    index = indexes[0]
    fields = {}
    for part in command[index][len("--python-args="):].split(","):
        if not part.startswith("lua_mifa_"):
            continue
        key, separator, value = part.partition("@")
        if (not separator or not re.fullmatch(r"lua_mifa_[a-z0-9_]+", key)
                or not re.fullmatch(r"[A-Za-z0-9_.-]+", value) or key == "lua_mifa_access"
                or fields.get(key, value) != value):
            raise ValueError("Invalid supervised map option: " + key)
        fields[key] = value
    if fields.get("lua_mifa_run") != folder.name:
        raise ValueError("Supervised room ID differs from map options")
    folder.mkdir(parents=True, exist_ok=True)
    token = uuid4().hex
    expires = int(time.time()) + 180
    content = f"MIFA_EDITOR_V1\n{expires}\n" + "".join(f"{k}={v}\n" for k, v in fields.items())
    issued = []
    try:
        for seat in range(1, players + 1):
            path = folder / f"editor-access-{token}-p{seat}.txt"
            with path.open("x", encoding="ascii", newline="\n") as out:
                issued.append(path)
                out.write(content)
        launch = list(command)
        launch[index] += ",lua_mifa_access@" + token
        yield launch
    finally:
        for path in issued:
            path.unlink(missing_ok=True)
