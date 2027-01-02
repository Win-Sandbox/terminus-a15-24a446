// Clone target-architecture prober. Tests whether A15's ANE compiler accepts
// an H13 target architecture for the compiler-clone carrier transport and
// whether a store from that route lands.
#import "store_probe.h"
#import "krw.h"
#import <mach/mach.h>
#import <mach/host_info.h>

static void SPLog(NSString *fmt, ...) {
    va_list ap; va_start(ap, fmt);
    NSString *line = [[NSString alloc] initWithFormat:fmt arguments:ap];
    va_end(ap);
    NSLog(@"[sp] %@", line);
    // mirror to layout_probe's live console buffer
    extern void LPAppendLineForUI(NSString *line);
    LPAppendLineForUI(line);
}

void StoreProbeStart(void (^finished)(BOOL ok, NSString *summary)) {
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSArray<NSString *> *archs = @[@"h13", @"h13p", @"h13g", @"h12"];
        NSString *idxPath = [NSHomeDirectory()
            stringByAppendingPathComponent:@"Documents/clone_arch_idx.txt"];
        NSInteger idx = [[NSString stringWithContentsOfFile:idxPath
                          encoding:NSUTF8StringEncoding error:NULL] integerValue];
        if (idx < 0 || idx >= (NSInteger)archs.count) idx = 0;
        NSString *arch = archs[idx];

        NSString *opt = [NSHomeDirectory()
            stringByAppendingPathComponent:@"Documents/enable_a15_krw_io"];
        [@"1" writeToFile:opt atomically:YES encoding:NSUTF8StringEncoding error:NULL];
        krw_probe_override_sink(0, 0);
        krw_probe_override_read_mode(2);   // relaxed restore verification
        krw_probe_set_clone_arch(arch.UTF8String);
        krw_probe_override_carrier_route(2); // force clone route

        SPLog(@"=== CLONE ARCH TEST %ld/%lu: arch=%@ ===",
              (long)idx + 1, (unsigned long)archs.count, arch);

        if (!krw_is_ready()) {
            int st = krw_init(^(NSString *l) { SPLog(@"%@", l); });
            if (st != KRWStatusOK) {
                NSString *m = [NSString stringWithFormat:@"%@: init failed: %@", arch, krw_last_error()];
                SPLog(@"%@", m);
                NSInteger next = (idx + 1 < (NSInteger)archs.count) ? idx + 1 : 0;
                [[NSString stringWithFormat:@"%ld", (long)next]
                    writeToFile:idxPath atomically:YES encoding:NSUTF8StringEncoding error:NULL];
                if (finished) finished(NO, m);
                return;
            }
        }

        SPLog(@"%@: krw_init OK — attempting a real kernel read (slot 1 header via plain path)...", arch);
        KRWInfo info = krw_info();
        uint64_t target = info.kernelBase;  // static kernel __TEXT start: magic 0xfeedfacf
        uint32_t magic[2] = {0, 0};
        int r = krw_kreadbuf(target, magic, sizeof(magic));
        SPLog(@"%@: kreadbuf(%#llx) r=%d words=%08x %08x (expect cffaedfe) err=%@",
              arch, target, r, magic[0], magic[1], krw_last_error());

        // Also try direct write via public API on a benign slot-2 count word
        uint64_t slot2Count = 0xfffffff00acec0c8ULL + info.kernelSlide + 2 * 0x28 + 0x20;
        int z = krw_kzero64(slot2Count);
        int m = krw_kmax64(slot2Count, 12);
        uint32_t w[16] = {0}; mach_msg_type_number_t c = 12;
        host_statistics64(mach_host_self(), 5, (host_info64_t)w, &c);
        SPLog(@"%@: write test r=%d/%d (count restore)", arch, z, m);

        NSInteger next = (idx + 1 < (NSInteger)archs.count) ? idx + 1 : 0;
        [[NSString stringWithFormat:@"%ld", (long)next]
            writeToFile:idxPath atomically:YES encoding:NSUTF8StringEncoding error:NULL];

        NSString *summary = [NSString stringWithFormat:@"%@: read r=%d [%08x %08x], init ok",
                             arch, r, magic[0], magic[1]];
        if (finished) finished(r == KRWStatusOK && magic[0] == 0xfeedfacf, summary);
    });
}
