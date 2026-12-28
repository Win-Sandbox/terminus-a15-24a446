#!/usr/bin/env python3
"""Fetch one member out of a remote IPSW with HTTP Range requests.

The restore image is several GB; only the zip central directory and the
kernelcache member are ever transferred (tens of MB).  Nothing is written to
disk except the requested member and the decompressed fileset kernelcache.

    python3 tools/partial_kernelcache.py \
        --url https://updates.cdn-apple.com/.../iPhone14,2_27.0.1_24A446_Restore.ipsw \
        --member kernelcache.release.iphone14 \
        --out kernelcache.release.iphone14.raw
"""

from __future__ import annotations

import argparse
import hashlib
import io
import pathlib
import sys
import urllib.request
import zipfile

UA = "partial-kernelcache/1"


class HttpRangeFile(io.RawIOBase):
    """Seekable read-only file over HTTP Range, with a small block cache."""

    BLOCK = 1 << 20

    def __init__(self, url: str) -> None:
        self.url = url
        request = urllib.request.Request(url, method="HEAD",
                                         headers={"User-Agent": UA})
        with urllib.request.urlopen(request, timeout=60) as response:
            self.size = int(response.headers["Content-Length"])
            self.ranges = response.headers.get("Accept-Ranges", "")
        if self.ranges.lower() != "bytes":
            # Apple's CDN omits Accept-Ranges on HEAD but answers 206 to a
            # ranged GET, so probe instead of trusting the advertisement.
            probe = urllib.request.Request(
                url, headers={"User-Agent": UA, "Range": "bytes=0-0"})
            with urllib.request.urlopen(probe, timeout=60) as response:
                if response.status != 206:
                    raise SystemExit(
                        f"range probe returned {response.status}, not 206")
        self.pos = 0
        self._block_off = -1
        self._block = b""
        self.transferred = 0

    # -- io plumbing ----------------------------------------------------
    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self.pos, io.SEEK_END: self.size}
        self.pos = max(0, base[whence] + offset)
        return self.pos

    def _fetch(self, start: int, end: int) -> bytes:
        end = min(end, self.size - 1)
        if start > end:
            return b""
        request = urllib.request.Request(
            self.url, headers={"User-Agent": UA,
                               "Range": f"bytes={start}-{end}"})
        with urllib.request.urlopen(request, timeout=120) as response:
            chunk = response.read()
        self.transferred += len(chunk)
        return chunk

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            n = self.size - self.pos
        if n == 0 or self.pos >= self.size:
            return b""
        end = self.pos + n
        if self._block_off <= self.pos and end <= self._block_off + len(self._block):
            start = self.pos - self._block_off
            self.pos = end
            return self._block[start:start + n]
        fetch_end = min(max(end, self.pos + self.BLOCK) - 1, self.size - 1)
        self._block = self._fetch(self.pos, fetch_end)
        self._block_off = self.pos
        self.pos += len(self._block)
        return self._block[:n]

    def readinto(self, buffer) -> int:
        data = self.read(len(buffer))
        buffer[:len(data)] = data
        return len(data)


def extract(remote: HttpRangeFile, info: zipfile.ZipInfo,
            block: int = 1 << 20):
    """Yield the decompressed member without zipfile's overlap guard.

    Apple's restore images trip Python's "overlapped entries" heuristic, so
    the local header is parsed by hand and the payload read by range.
    """
    import struct
    import zlib

    remote.seek(info.header_offset)
    header = remote.read(30)
    if len(header) != 30:
        raise SystemExit("short local file header")
    signature, _, _, _, _, _, _, _, _, name_len, extra_len = struct.unpack(
        "<IHHHHHIIIHH", header)
    if signature != 0x04034B50:
        raise SystemExit(f"bad local header signature {signature:#x}")
    data_offset = info.header_offset + 30 + name_len + extra_len
    remote.seek(data_offset)

    if info.compress_type == zipfile.ZIP_STORED:
        remaining = info.file_size
        while remaining:
            chunk = remote.read(min(block, remaining))
            if not chunk:
                raise SystemExit("truncated stored member")
            remaining -= len(chunk)
            yield chunk
        return
    if info.compress_type != zipfile.ZIP_DEFLATED:
        raise SystemExit(f"unsupported compression {info.compress_type}")

    inflater = zlib.decompressobj(-15)
    remaining = info.compress_size
    while remaining:
        chunk = remote.read(min(block, remaining))
        if not chunk:
            raise SystemExit("truncated deflate member")
        remaining -= len(chunk)
        out = inflater.decompress(chunk)
        if out:
            yield out
    tail = inflater.flush()
    if tail:
        yield tail


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--member", default="kernelcache.release.iphone14")
    parser.add_argument("--out", type=pathlib.Path, required=True)
    parser.add_argument("--sha256", help="expected digest of the decompressed member")
    args = parser.parse_args()

    remote = HttpRangeFile(args.url)
    print(f"ipsw={remote.size} bytes", file=sys.stderr)

    with zipfile.ZipFile(io.BufferedReader(remote, buffer_size=1 << 16)) as zf:
        names = [i.filename for i in zf.infolist()]
        matches = [n for n in names if n.rsplit("/", 1)[-1] == args.member]
        if len(matches) != 1:
            hits = [n for n in names if "kernelcache" in n]
            raise SystemExit(f"member {args.member!r}: {len(matches)} matches; "
                             f"kernelcache candidates={hits[:8]}")
        info = zf.getinfo(matches[0])
        print(f"member={matches[0]} compressed={info.compress_size} "
              f"raw={info.file_size} method={info.compress_type}",
              file=sys.stderr)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        written = 0
        with open(args.out, "wb") as out:
            for chunk in extract(remote, info):
                digest.update(chunk)
                out.write(chunk)
                written += len(chunk)
        print(f"wrote {written} bytes -> {args.out}", file=sys.stderr)
        print(f"sha256={digest.hexdigest()}", file=sys.stderr)
        print(f"transferred={remote.transferred} bytes", file=sys.stderr)
        if args.sha256 and digest.hexdigest() != args.sha256:
            raise SystemExit("sha256 mismatch")


if __name__ == "__main__":
    main()
