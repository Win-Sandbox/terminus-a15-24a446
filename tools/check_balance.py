"""Crude delimiter balance check for the touched C/ObjC/Swift sources.

String and comment stripping is intentionally conservative: escaped quotes and
escaped backslashes are handled so that a `\"` inside a literal does not end it.
This is not a compiler; it only catches "I dropped a brace" mistakes.
"""

import pathlib
import re
import sys

FILES = [
    "demo/app/remotecall/layout_probe.m",
    "demo/app/remotecall/layout_probe.h",
    "demo/app/remotecall/offsets_24a94425.h",
    "demo/app/demo_target.m",
    "demo/app/demo_target.h",
    "demo/app/demo_run.m",
    "demo/app/bridging_header.h",
]

STRING = re.compile(r'@?"(?:[^"\\]|\\.)*"', re.S)
CHARLIT = re.compile(r"'(?:[^'\\]|\\.)*'", re.S)
LINE_COMMENT = re.compile(r"//[^\n]*")
BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)

PAIRS = {"(": ")", "{": "}", "[": "]"}


def strip(text: str) -> str:
    text = BLOCK_COMMENT.sub(" ", text)
    text = LINE_COMMENT.sub(" ", text)
    text = STRING.sub('""', text)
    text = CHARLIT.sub("''", text)
    return text


def check(path: pathlib.Path) -> int:
    raw = path.read_text(encoding="utf-8")
    text = strip(raw)
    stack: list[tuple[str, int]] = []
    line = 1
    problems = 0
    for ch in text:
        if ch == "\n":
            line += 1
        elif ch in PAIRS:
            stack.append((ch, line))
        elif ch in PAIRS.values():
            if not stack:
                print(f"{path}:{line}: unmatched {ch!r}")
                problems += 1
                continue
            opener, opened_at = stack.pop()
            if PAIRS[opener] != ch:
                print(f"{path}:{line}: {ch!r} closes {opener!r} opened on line {opened_at}")
                problems += 1
    for opener, opened_at in stack:
        print(f"{path}:{opened_at}: {opener!r} never closed")
        problems += 1
    nonascii = sum(1 for b in raw.encode("utf-8") if b > 0x7F)
    status = "OK" if problems == 0 else f"{problems} problem(s)"
    print(f"{str(path):45s} {status:18s} utf8-nonascii={nonascii}")
    return problems


def main() -> None:
    total = sum(check(pathlib.Path(name)) for name in FILES)
    raise SystemExit(1 if total else 0)


if __name__ == "__main__":
    main()
