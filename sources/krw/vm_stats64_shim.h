#ifndef KRW_VM_STATS64_SHIM_H
#define KRW_VM_STATS64_SHIM_H

#import <mach/mach.h>
#import <mach/host_info.h>

// iOS 27.0 widened HOST_VM_INFO64 to 104 words (0x1a0 bytes). Xcode 26.x
// ships an SDK whose header still describes the 62-word layout, so builds on
// older toolchains either fail the layout assertions or hand the kernel a
// buffer that is too small. Terminus only ever uses this type as an opaque
// copyout buffer (memset + host_statistics64), so pin the exact 27.0 geometry
// locally instead of trusting the SDK.
#if defined(__IPHONE_OS_VERSION_MAX_ALLOWED) && \
    __IPHONE_OS_VERSION_MAX_ALLOWED < 270000

typedef struct {
    uint64_t words[0x68];
} vm_statistics64_ios27 __attribute__((aligned(16)));

#undef HOST_VM_INFO64_COUNT
#define HOST_VM_INFO64_COUNT 0x68

#else

typedef vm_statistics64_data_t vm_statistics64_ios27;

#endif

#endif
