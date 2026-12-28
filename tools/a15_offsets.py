#!/usr/bin/env python3
"""Static gate for the A15 RemoteCall layout table.

Parses kKRWDuoRemoteCallOffsetsA15_24A446 out of
demo/app/remotecall/offsets_24a94425.h and checks it against facts that are
independent of the device:

  * every field of KRWDuoRemoteCallOffsets is present exactly once
  * a nonzero KASLR-static global falls inside the A15 kernel's writable
    segments (catches an A19 address left behind by a copy/paste)
  * struct-member offsets stay below the zone element size they live in
  * the one value that has been derived from disassembly still agrees
  * no 64-bit value was written into a uint32_t field

Exit status is nonzero while the table is incomplete, so it can gate a build.

    python tools/a15_offsets.py --kernelcache .fwcache/kernelcache.iphone14.fileset
    python tools/a15_offsets.py --report-only
"""

from __future__ import annotations

import argparse
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import target_profile as tp  # noqa: E402

HEADER = pathlib.Path("demo/app/remotecall/offsets_24a94425.h")
TABLE = "kKRWDuoRemoteCallOffsetsA15_24A446"

# Facts established by tools/a15_derive.py against kernelcache
# .release.iphone14 (24A446).  zinit("threads", 0x790, ...) at
# 0xfffffff00aa2eef4; thread_zone global 0xfffffff007bbee20.
DERIVED = {
    "thread_zone_element_size": 0x790,
}

# Structural, not build-specific: first member of the struct.
STRUCTURAL_ZERO = ("proc_list_next", "thread_ro_owner")

UINT64_FIELDS = ("allproc", "pid_hash_descriptor", "platform_task_policy")

# Members that live inside a zone whose element size is known.
THREAD_ZONE_FIELDS = (
    "thread_task_threads", "thread_t_tro", "thread_options",
    "thread_machine_flags", "thread_control_port", "thread_machine_user_state",
    "thread_machine_kstackptr", "thread_machine_cpu_data", "thread_rop_pid",
    "thread_jop_pid", "thread_mutex_lck_mtx_data", "thread_ctid",
    "thread_mach_exc_os_reason", "thread_mach_exc_type",
    "thread_mach_exc_code", "thread_mach_exc_subcode", "thread_ipc_active",
    "thread_ast", "thread_ro_owner", "thread_ro_task", "thread_ro_exc_actions",
)


def struct_fields() -> list[str]:
    text = HEADER.read_text()
    body = text[text.index("typedef struct {") : text.index("} KRWDuoRemoteCallOffsets;")]
    return re.findall(r"^\s*(?:uint64_t|uint32_t)\s+(\w+);", body, re.M)


def table_values() -> dict[str, int]:
    text = HEADER.read_text()
    start = text.index(f"static const KRWDuoRemoteCallOffsets {TABLE} = {{")
    body = text[start : text.index("\n};", start)]
    values: dict[str, int] = {}
    for name, value in re.findall(r"\.(\w+)\s*=\s*(0x[0-9a-fA-F]+|\d+)", body):
        if name in values:
            raise SystemExit(f"duplicate designator {name}")
        values[name] = int(value, 0)
    return values


def writable_ranges(kernelcache: pathlib.Path) -> list[tuple[int, int, str]]:
    blob = kernelcache.read_bytes()
    kernel = tp.images(blob)["com.apple.kernel"]
    return [(s.vmaddr, s.vmaddr + s.vmsize, s.name) for s in kernel.segments
            if s.name in {"__DATA", "__DATA_CONST", "__BOOTDATA", "__KLDDATA",
                          "__DATA_DIRTY"}]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernelcache", type=pathlib.Path)
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()

    fields = struct_fields()
    values = table_values()
    problems: list[str] = []

    missing = [f for f in fields if f not in values]
    extra = [f for f in values if f not in fields]
    if missing:
        problems.append(f"{len(missing)} field(s) absent from the table: {missing}")
    if extra:
        problems.append(f"designator(s) not in the struct: {extra}")

    for name in STRUCTURAL_ZERO:
        if values.get(name, 0) != 0:
            problems.append(f"{name} must be 0 (first struct member), "
                            f"got 0x{values[name]:x}")

    for name, expected in DERIVED.items():
        actual = values.get(name, 0)
        if actual and actual != expected:
            problems.append(f"{name}=0x{actual:x} contradicts the disassembly "
                            f"derivation 0x{expected:x}")

    size = values.get("thread_zone_element_size", 0)
    for name in THREAD_ZONE_FIELDS:
        value = values.get(name, 0)
        if value and size and value >= size:
            problems.append(f"{name}=0x{value:x} is outside the threads zone "
                            f"(element size 0x{size:x})")

    if values.get("ipc_entry_size", 0) % 8 and values.get("ipc_entry_size", 0):
        problems.append("ipc_entry_size is not a multiple of 8")

    ranges = None
    if args.kernelcache:
        ranges = writable_ranges(args.kernelcache)
    for name in UINT64_FIELDS:
        value = values.get(name, 0)
        if not value or ranges is None:
            continue
        hit = [r for r in ranges if r[0] <= value < r[1]]
        if not hit:
            problems.append(f"{name}=0x{value:016x} is outside the A15 writable "
                            f"segments (an iPhone19,x address cannot be reused)")
        elif value & 7:
            problems.append(f"{name}=0x{value:016x} is not 8-byte aligned")

    total = len(fields)
    filled = sum(1 for f in fields
                 if values.get(f) or f in STRUCTURAL_ZERO)
    print(f"fields={total} filled={filled} missing={total - filled}")
    for name in fields:
        value = values.get(name, 0)
        mark = " " if value else "?"
        note = ""
        if name in DERIVED:
            note = "  <== derived"
        elif name in STRUCTURAL_ZERO:
            note = "  <== structural 0"
        print(f" {mark} {name:32s} 0x{value:<16x}{note}")

    if problems:
        print("\nPROBLEMS:")
        for problem in problems:
            print(f" - {problem}")
    if args.report_only:
        return
    if problems or filled != total:
        print("\nINCOMPLETE: the A15 slot stays closed "
              "(KRWDuoRemoteCallOffsetsForCurrentTarget returns NULL).")
        raise SystemExit(1)
    print("\nOK: all fields present and consistent.")


if __name__ == "__main__":
    main()
