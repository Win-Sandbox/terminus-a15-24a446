#!/usr/bin/env python3

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
KRW = ROOT.parent / "sources" / "krw"


def read(path: Path) -> str:
    # Explicit UTF-8: the default is locale-dependent, and a cp936 host
    # cannot decode a legit em dash in a source comment.
    return path.read_text(encoding="utf-8", errors="strict")


def main() -> None:
    project = read(ROOT / "Demo.xcodeproj" / "project.pbxproj")
    assert "PRODUCT_BUNDLE_IDENTIFIER = com.forcequit.demo;" in project
    assert "name = Demo;" in project
    assert "DEVELOPMENT_TEAM" not in project
    assert "/Users/" not in project
    assert "../sources/krw" in project
    assert "../sources/kaslr" in project
    assert "kaslr_slide.c in Sources" in project
    assert "grabkernel.m in Sources" in project
    assert (KRW / "krw.m").is_file()

    runner = read(APP / "demo_run.m")
    targets = read(APP / "demo_target.m")
    lease = read(APP / "bulk_session_lease.m")
    for value in (
        "iPhone12,8",
        "24B156",
        "iPhone19,2",
        "24A446",
        "iPhone19,4",
        "24A94425",
        "iPhone14,2",
        "iPhone14,3",
        "RCDemoTargetA15Phone24A446",
    ):
        assert value in targets
    assert "RCDemoTargetA15Phone24A446" in runner
    assert "RCDemoTargetUnsupported" in runner
    assert "krw_duo_remote_call" in runner
    assert "bulk_session.open" in lease

    duo = read(APP / "remotecall" / "duo_milestone.m")
    offsets = read(APP / "remotecall" / "offsets_24a94425.h")
    for invariant in (
        "RCPrepareCrossProcessExceptionReply",
        "RCThreadInMachException",
        "no-ptrauth",
        "replaceable_same_boot=1",
        "krw_duo_remote_call",
        "restore=outer-run-loop",
        "24A446 final nested run loop is disabled",
    ):
        assert invariant in duo
    for value in ("0xfffffe000b7c8840", "0xfffffe000b87f948"):
        assert value in offsets
    # A15 slot exists and stays closed (allproc == 0) until derived.
    assert "KRWDuoRemoteCallTargetA15_24A446" in offsets
    assert "kKRWDuoRemoteCallOffsetsA15_24A446" in offsets
    assert "KRWDuoRemoteCallTargetA15_24A446.allproc == 0" not in offsets
    assert "kKRWDuoRemoteCallOffsetsA15_24A446.allproc == 0" in offsets

    # A15 KRW profile keeps engine-setup capabilities (needed for EXACT_SCRATCH
    # preparation during krw_init), while public I/O stays gated in krw_api.m
    # until stores land on A15 hardware.
    api_src = read(ROOT.parent / "sources" / "krw" / "krw_api.m")
    assert "KRWPublicIOSystemIsA15" in api_src
    assert "KRWPublicIOSystemOptedIn" in api_src
    assert api_src.count("is blocked on A15") >= 9
    run_m = read(APP / "demo_run.m")
    assert "A15/24A446 overlay is blocked" in run_m

    # Layout probe: wired into the target, and read-only by construction.
    for marker in ("layout_probe.h", "layout_probe.m in Sources"):
        assert marker in project, marker
    probe = read(APP / "remotecall" / "layout_probe.m")
    for forbidden in ("krw_kwrite", "krw_kzero", "krw_kmax", "krw_kwritebuf"):
        assert forbidden not in probe, f"probe must stay read-only: {forbidden}"
    for required in ("krw_kreadbuf", "LPValidateChain", "allproc", "proc_task"):
        assert required in probe, required

    print("PASS")


if __name__ == "__main__":
    main()
