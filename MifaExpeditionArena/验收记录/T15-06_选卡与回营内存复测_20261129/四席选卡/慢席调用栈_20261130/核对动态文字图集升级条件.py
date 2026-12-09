"""Verify the same-build texture rectangle allocator, upgrade request and size selection."""
import argparse
import hashlib
import json
import mmap
from pathlib import Path
import struct

from capstone import Cs, CS_ARCH_X86, CS_MODE_64

cli = argparse.ArgumentParser(description=__doc__)
cli.add_argument('image', type=Path)
cli.add_argument('output', type=Path)
args = cli.parse_args()
checks = {
    'lookup_existing_key_then_check_requested_width_and_height': [
        (0xa14b43, 0xa14b89, (0xa14b52, 0xa14b5b, 0xa14b68, 0xa14b6f, 0xa14b80))],
    'on_miss_try_to_fit_rectangle_then_set_request_if_it_fails': [
        (0x4b6c44, 0x4b6cb1, (0x4b6c4a, 0x4b6c4e, 0x4b6c59, 0x4b6c67, 0x4b6c6a, 0x4b6c88, 0x4b6c8b, 0x4b6c92, 0x4b6c97, 0x4b6c99, 0x4b6cad)),
        (0xa1438c, 0xa143a7, (0xa1438c, 0xa14390, 0xa14394, 0xa14398, 0xa1439a, 0xa1439e, 0xa143a1)),
        (0xa1440c, 0xa14422, (0xa1440c, 0xa14412, 0xa14418, 0xa1441b, 0xa1441d, 0xa14420)),
        (0xa14489, 0xa1449a, (0xa14489, 0xa1448c, 0xa14498)),
        (0xa144af, 0xa144d3, (0xa144b2, 0xa144bd, 0xa144ca, 0xa144cf))],
    'sweep_expired_rectangles_then_request_next_size_if_nothing_was_removed': [
        (0x4b81c2, 0x4b81d5, (0x4b81c2, 0x4b81c5, 0x4b81c8, 0x4b81d0)),
        (0xa14922, 0xa1492e, (0xa14922,)),
        (0xa1494f, 0xa14955, (0xa1494f,)),
        (0xa1498f, 0xa149aa, (0xa14996, 0xa1499b, 0xa1499e, 0xa149a7)),
        (0xa14a35, 0xa14a52, (0xa14a35, 0xa14a44, 0xa14a4c)),
        (0xa14a69, 0xa14a8e, (0xa14a71, 0xa14a74, 0xa14a76, 0xa14a79, 0xa14a82, 0xa14a89))],
    'advance_one_level_unless_pending_or_already_at_four': [
        (0x4e1650, 0x4e1667, (0x4e1650, 0x4e1654, 0x4e1656, 0x4e1659, 0x4e165b, 0x4e165d, 0x4e165f, 0x4e1663))],
    'rebuild_with_stored_level_and_clear_pending_flag': [
        (0x4e1512, 0x4e1518, (0x4e1512, 0x4e1516)),
        (0x4e154f, 0x4e1583, (0x4e154f, 0x4e1553, 0x4e1559, 0x4e157d)),
        (0x4e15f2, 0x4e1641, (0x4e15fe, 0x4e1602, 0x4e1607, 0x4e160c, 0x4e160f, 0x4e1611, 0x4e161a, 0x4e161f, 0x4e1629, 0x4e162e))],
}
with args.image.open('rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
    digest = hashlib.sha256(data).hexdigest()
    if digest != 'e0ea7374ebf15da0c45bf7572b66b8b60f9c988035ed1a065a2e22b0f920d6ed':
        raise SystemExit('Different game image')
    pe, = struct.unpack_from('<I', data, 60)
    sections = pe + 24 + struct.unpack_from('<H', data, pe + 20)[0]
    nsections, = struct.unpack_from('<H', data, pe + 6)
    mapping = [struct.unpack_from('<4I', data, sections + i * 40 + 8) for i in range(nsections)]
    report = {'image_sha256': digest, 'source': 'static same-build image', 'branches': {}}
    decoder = Cs(CS_ARCH_X86, CS_MODE_64)
    for purpose, ranges in checks.items():
        report['branches'][purpose] = decoded = []
        for start, end, selected in ranges:
            section, = [s for s in mapping if s[1] <= start and end <= s[1] + s[2]]
            pos = start - section[1] + section[3]
            rows = [[hex(i.address), i.mnemonic, i.op_str] for i in decoder.disasm(data[pos:pos+end-start], start) if i.address in selected]
            if [int(row[0], 16) for row in rows] != list(selected):
                raise ValueError((purpose, hex(start), rows))
            decoded.extend(rows)
args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
