# Tools

- `target_profile.py` derives and checks exact-build profile data.
- `model_building/` contains the retained HWX carrier builders and inspector.
- `remotecall_layout/` contains the XNU layout probes used for RemoteCall.
- `duo_write_debug/` contains the Duo model-value inspector.
- `a15_derive.py` derives structural zone sizes (e.g. `thread` `0x790`) from
  A15 24A446 disassembly.
- `a15_offsets.py` gates `kKRWDuoRemoteCallOffsetsA15_24A446` (`--report-only`
  inspects without failing; exit 1 while the table is incomplete).
