"""Run the bundled Y3 class, trigger, unit and GC regressions against both GC implementations."""
import argparse
import ctypes as ct
from hashlib import sha256
from pathlib import Path


EVIDENCE = Path(__file__).resolve().parent
PROJECT = next(p for p in EVIDENCE.parents if (p / "header.project").is_file())
SDK = PROJECT / "maps" / "EntryMap" / "script" / "y3"
MODULES = (
    "tools.class", "tools.utility", "tools.linked-table", "tools.gc", "util.event", "util.event_manager",
    "util.trigger", "util.ref", "game.core_object_event", "meta.event", "util.get_master", "object.editable_object.unit",
)


def run(library, gc_file, fixed):
    parts = ["FIXED=" + ("true" if fixed else "false")]
    for name in MODULES:
        path = gc_file if name == "tools.gc" else SDK / (name.replace(".", "/") + ".lua")
        body = path.read_text(encoding="utf-8-sig")
        if "]=====]" in body:
            raise ValueError(f"Embedded module delimiter in {name}")
        parts.append(f"package.preload['y3.{name}']=assert(load([=====[{body}]=====], '@y3/{name}.lua'))")
    parts.extend(("local function test()", (EVIDENCE / "gc_host_regression.lua").read_text(encoding="utf-8"),
                  "end", "local ok,result=xpcall(test,debug.traceback)", "assert(ok,result)", "return result"))
    chunk = "\n".join(parts).encode("utf-8")
    state = library.luaL_newstate()
    if not state:
        raise MemoryError("Could not create Lua state")
    try:
        library.luaL_openlibs(state)
        status = library.luaL_loadbufferx(state, chunk, len(chunk), b"@gc-host-regression", None)
        if status == 0:
            status = library.lua_pcallk(state, 0, 1, 0, 0, None)
        result = library.lua_tolstring(state, -1, None).decode("utf-8")
        if status:
            raise RuntimeError(result)
        return result
    finally:
        library.lua_close(state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lua-dll", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    library = ct.CDLL(str(args.lua_dll.resolve()))
    pointer, string = ct.c_void_p, ct.c_char_p
    for name, result, inputs in (
        ("luaL_newstate", pointer, []), ("luaL_openlibs", None, [pointer]),
        ("luaL_loadbufferx", ct.c_int, [pointer, string, ct.c_size_t, string, string]),
        ("lua_pcallk", ct.c_int, [pointer, ct.c_int, ct.c_int, ct.c_int, ct.c_ssize_t, pointer]),
        ("lua_tolstring", string, [pointer, ct.c_int, pointer]), ("lua_close", None, [pointer]),
    ):
        function = getattr(library, name)
        function.restype, function.argtypes = result, inputs
    lines = []
    for label, path, fixed in (("original", EVIDENCE / "gc_original.lua", False),
                               ("fixed", SDK / "tools" / "gc.lua", True)):
        lines.extend((f"{label} sha256={sha256(path.read_bytes()).hexdigest()}", run(library, path, fixed)))
    output = "\n".join(lines) + "\n"
    print(output, end="")
    if args.output:
        args.output.write_text(output, encoding="utf-8")


if __name__ == "__main__":
    main()
