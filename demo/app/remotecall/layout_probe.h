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

NS_ASSUME_NONNULL_END
