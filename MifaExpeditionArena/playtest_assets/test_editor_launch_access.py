"""Check the host-side lifetime and isolation of supervised editor tickets."""
from pathlib import Path
from tempfile import TemporaryDirectory

from editor_launch_access import room_access


def command(room, mode):
    return ["--dx11", f"--python-args=type@editor_game,lua_mifa_run@{room},lua_mifa_meta@{mode}"]


def check():
    with TemporaryDirectory() as temporary:
        parent = Path(temporary)
        writer, reader = (parent / (letter * 32) for letter in "ab")
        initial = command(writer.name, "write")
        with room_access(writer, 2, initial) as first:
            assert first != initial and "lua_mifa_access" not in initial[1]
            files = sorted(writer.glob("editor-access*"))
            assert len(files) == 2 and files[0].name.endswith("-p1.txt") and files[1].name.endswith("-p2.txt")
            before = files[0].read_text(encoding="ascii")
            assert files[1].read_text(encoding="ascii") == before
            assert "lua_mifa_meta=write\n" in before and "lua_mifa_run=" + writer.name in before
            files[0].unlink()  # P1 consumes its ticket; the supervisor still owns P2 cleanup.
            try:
                with room_access(reader, 1, command(reader.name, "read")) as second:
                    assert first[1].split("access@")[1] != second[1].split("access@")[1]
                    contents = next(reader.glob("editor-access*")).read_text(encoding="ascii")
                    assert "lua_mifa_meta=read\n" in contents and writer.name not in contents
                    raise RuntimeError("controlled supervisor interruption")
            except RuntimeError as exc:
                assert str(exc) == "controlled supervisor interruption"
            assert not list(reader.glob("editor-access*")) and files[1].exists()
        assert not list(writer.glob("editor-access*"))
        for malformed in (command(reader.name, "write"), [initial[0]],
                          [initial[0], initial[1] + ",lua_mifa_meta@read"],
                          [initial[0], initial[1] + ",lua_mifa_access@invalid"]):
            try:
                with room_access(writer, 1, malformed):
                    raise AssertionError("invalid launch granted")
            except ValueError:
                assert not list(writer.glob("editor-access*"))
    print("EDITOR_TICKETS_END seats=2 rooms=2 malformed=4 consumed=1 cleanup_after_exit=1 cleanup_after_exception=1")


if __name__ == "__main__":
    check()
