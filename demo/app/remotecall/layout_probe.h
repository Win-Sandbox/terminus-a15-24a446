#import <Foundation/Foundation.h>

#import "krw.h"

NS_ASSUME_NONNULL_BEGIN

/// Read-only derivation of the A15 RemoteCall layout offsets.
///
/// Every step is an invariant search over kernel memory: a candidate is only
/// reported when a structural property holds across several objects (list
/// back-pointers, pointer round-trips, string matches).  No kernel write of any
/// kind is issued - the only failure mode is a bad read, which panics at worst
/// and never leaves state behind.
///
/// The result is written to Documents/layout_probe.json and also echoed to the
/// log block, one line per step.
FOUNDATION_EXPORT void LayoutProbeStart(void (^ _Nullable finished)(
    BOOL ok, NSString *summary));

/// Clears any active probe overrides, then runs the bounded read/write/restore
/// regression (krw_run_probe) on the profile's own configuration. With the A15
/// profile sealed to init-only capabilities it is expected to stop at the
/// capability gate until KRW read/write is proven on this build.
/// This is the demo-app equivalent of the Terminus shell's RUN TESTS button.
FOUNDATION_EXPORT void LayoutSelfTestStart(void (^ _Nullable finished)(
    BOOL ok, NSString *summary));

/// Read-only, userland-only: dumps host_statistics64 for every flavor 1..15 so
/// we can see which cache slots are populated and observable on this build.
/// Issues no kernel writes and needs no KRW session.
FOUNDATION_EXPORT void LayoutStatsDumpStart(void (^ _Nullable finished)(
    BOOL ok, NSString *summary));

/// Last `maxLines` probe lines, newest last. Safe to call from the main thread
/// while a probe is running; used by the in-app live console.
FOUNDATION_EXPORT NSString *LayoutProbeTail(NSUInteger maxLines);

NS_ASSUME_NONNULL_END
