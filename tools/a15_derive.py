#!/usr/bin/env python3
"""Derive A15 RemoteCall layout candidates from an exact-build fileset kernelcache.

Only candidates are printed: every value still has to be cross-checked against a
second, independent instruction site (or a live read) before it goes into
kKRWDuoRemoteCallOffsetsA15_24A446.

    python tools/a15_derive.py .fwcache/kernelcache.iphone14.fileset --zone threads
"""

from __future__ import annotations

import argparse
import pathlib
import re
import struct
import sys

import capstone

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import target_profile as tp  # noqa: E402

CS = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM)
CS.detail = False


def file_to_vm(image: tp.Image, offset: int) -> int | None:
    for segment in image.segments:
        if segment.fileoff <= offset < segment.fileoff + segment.filesize:
            return segment.vmaddr + (offset - segment.fileoff)
    return None


def vm_to_file(image: tp.Image, address: int) -> int | None:
    for segment in image.segments:
        if segment.vmaddr <= address < segment.vmaddr + segment.vmsize:
            return segment.fileoff + (address - segment.vmaddr)
    return None


def cstring_offsets(blob: bytes, needle: bytes) -> list[int]:
    hits, cursor = [], 0
    while True:
        cursor = blob.find(needle + b"\0", cursor)
        if cursor < 0:
            return hits
        hits.append(cursor)
        cursor += 1


def adrp_refs(blob: bytes, image: tp.Image, target: int) -> list[int]:
    """Instruction offsets in __TEXT_EXEC that materialise `target` via adrp/add."""
    text = image.segment("__TEXT_EXEC")
    code = blob[text.fileoff : text.fileoff + text.filesize]
    hits = []
    for offset in range(0, len(code) - 8, 4):
        word = struct.unpack_from("<I", code, offset)[0]
        if word & 0x9F000000 != 0x90000000:
            continue
        add = struct.unpack_from("<I", code, offset + 4)[0]
        if add & 0xFF000000 != 0x91000000:
            continue
        try:
            pc = text.vmaddr + offset
            address = tp.adrp_add_address(pc, word, add)
        except ValueError:
            continue
        if address == target:
            hits.append(offset)
    return hits


def disasm(blob: bytes, image: tp.Image, offset: int, count: int):
    text = image.segment("__TEXT_EXEC")
    start = text.fileoff + offset
    code = blob[start : start + count * 4]
    return list(CS.disasm(code, text.vmaddr + offset))


def zone_inits(blob: bytes, image: tp.Image):
    """Yield (zone name, element size) for zinit(name, size, ...) call sites.

    zinit(x0 = cstring, w1 = size, ...) so a mov w1 IMM shortly before the bl
    gives sizeof(struct ...) for that zone.  movk continuation is handled.
    """
    text = image.segment("__TEXT_EXEC")
    code = blob[text.fileoff : text.fileoff + text.filesize]
    cstrings = [s for s in image.segments if s.name in {"__TEXT", "__DATA_CONST"}
                or "__cstring" in s.name]
    for offset in range(0, len(code) - 40, 4):
        word = struct.unpack_from("<I", code, offset)[0]
        if word & 0x9F000000 != 0x90000000:
            continue
        add = struct.unpack_from("<I", code, offset + 4)[0]
        if add & 0xFF000000 != 0x91000000:
            continue
        try:
            address = tp.adrp_add_address(text.vmaddr + offset, word, add)
        except ValueError:
            continue
        fileoff = vm_to_file(image, address)
        if fileoff is None:
            continue
        end = blob.find(bytes([0]), fileoff, fileoff + 64)
        if end < 0 or end == fileoff:
            continue
        name = blob[fileoff:end]
        if not all(0x20 <= c < 0x7F for c in name):
            continue
        window = list(CS.disasm(code[offset + 8 : offset + 40],
                                text.vmaddr + offset + 8))
        size, size_known = 0, False
        for insn in window:
            if insn.mnemonic == "mov" and insn.op_str.startswith("w1, #"):
                size = int(insn.op_str.split("#")[1], 0)
                size_known = True
            elif size_known and insn.mnemonic == "movk" and                     insn.op_str.startswith("w1, #"):
                imm, shift = 0, 0
                tokens = re.findall(r"#?(0x[0-9a-fA-F]+|\d+)", insn.op_str)
                if tokens:
                    imm = int(tokens[0], 0)
                if len(tokens) > 1:
                    shift = int(tokens[1], 0)
                size |= imm << shift
            elif insn.mnemonic == "bl" and size_known:
                yield name.decode(), size, insn.address, insn.op_str
                break


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernelcache", type=pathlib.Path)
    parser.add_argument("--zone", default="threads")
    parser.add_argument("--window", type=int, default=10)
    parser.add_argument("--zones-all", action="store_true",
                        help="dump every zinit(name, size) call site")
    args = parser.parse_args()

    blob = args.kernelcache.read_bytes()
    members = tp.images(blob)
    kernel = members["com.apple.kernel"]

    if args.zones_all:
        hits = list(zone_inits(blob, kernel))
        # The allocator is one function: take the callee seen on the known
        # "threads" site and keep only hits that call it.
        anchor = [h for h in hits if h[0] == args.zone]
        if not anchor:
            raise SystemExit(f"no {args.zone!r} call site")
        callee = anchor[0][3]
        print(f"allocator callee {callee} (from {args.zone!r})")
        seen = {}
        for name, size, pc, bl in hits:
            if bl != callee:
                continue
            seen.setdefault((name, size), pc)
        for (name, size), pc in sorted(seen.items()):
            print(f"{name:24s} size=0x{size:<8x} ({size:>7d})  call @0x{pc:016x}")
        return

    print(f"kernel text   0x{kernel.segment('__TEXT').vmaddr:016x}")
    print(f"kernel exec   0x{kernel.segment('__TEXT_EXEC').vmaddr:016x}")

    for offset in cstring_offsets(blob, args.zone.encode()):
        address = file_to_vm(kernel, offset)
        if address is None:
            continue
        refs = adrp_refs(blob, kernel, address)
        if not refs:
            continue
        print(f"\n== {args.zone!r} @ 0x{address:016x}  xrefs={len(refs)}")
        for ref in refs:
            print(f"-- xref at 0x{kernel.segment('__TEXT_EXEC').vmaddr + ref:016x}")
            for insn in disasm(blob, kernel, ref, args.window):
                imm = ""
                if insn.mnemonic == "mov" and insn.op_str.startswith("w") and "#" in insn.op_str:
                    imm = f"   <- imm {insn.op_str.split('#')[1]}"
                print(f"   {insn.address:016x}  {insn.mnemonic:8s} {insn.op_str}{imm}")


if __name__ == "__main__":
    main()
