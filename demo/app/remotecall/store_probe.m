// Clone directory / load-method experiment.
#import "store_probe.h"
#import "krw.h"
#import <mach/mach.h>
#import <mach/host_info.h>

extern void LPAppendLineForUI(NSString *line);
static void SPLog(NSString *fmt, ...) {
    va_list ap; va_start(ap, fmt);
    NSString *line = [[NSString alloc] initWithFormat:fmt arguments:ap];
    va_end(ap);
    NSLog(@"[sp] %@", line);
    LPAppendLineForUI(line);
}

void StoreProbeStart(void (^finished)(BOOL ok, NSString *summary)) {
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSArray<NSArray *> *cases = @[
            @[@"h12g", @2],   // exact 4-byte MLIR token "h12g" + XPC clone load
            @[@"h13g", @2],   // "h13g" MLIR token + XPC clone load
            @[@"h12g", @3],   // clone copies file, then normal client loadModel on it
            @[@"h13g", @3],   // "h13g" token + normal client loadModel
        ];
        NSString *idxPath = [NSHomeDirectory()
            stringByAppendingPathComponent:@"Documents/clone_case_idx.txt"];
        NSInteger idx = [[NSString stringWithContentsOfFile:idxPath
                          encoding:NSUTF8StringEncoding error:NULL] integerValue];
        if (idx < 0 || idx >= (NSInteger)cases.count) idx = 0;
        NSString *arch = cases[idx][0];
        int route = [cases[idx][1] intValue];

        NSString *opt = [NSHomeDirectory()
            stringByAppendingPathComponent:@"Documents/enable_a15_krw_io"];
        [@"1" writeToFile:opt atomically:YES encoding:NSUTF8StringEncoding error:NULL];
        krw_probe_override_sink(0, 0);
        krw_probe_override_read_mode(2);
        krw_probe_set_clone_arch(arch.UTF8String);
        krw_probe_override_carrier_route(route);

        SPLog(@"=== CASE %ld/%lu arch=%@ route=%d ===",
              (long)idx+1, (unsigned long)cases.count, arch, route);
        if (!krw_is_ready()) {
            int st = krw_init(^(NSString *l) { SPLog(@"%@", l); });
            if (st != KRWStatusOK) {
                NSString *m = [NSString stringWithFormat:@"%@/r%d init failed: %@", arch, route, krw_last_error()];
                SPLog(@"%@", m);
                NSInteger next = (idx + 1 < (NSInteger)cases.count) ? idx + 1 : 0;
                [[NSString stringWithFormat:@"%ld", (long)next]
                    writeToFile:idxPath atomically:YES encoding:NSUTF8StringEncoding error:NULL];
                if (finished) finished(NO, m);
                return;
            }
        }
        SPLog(@"%@/r%d krw_init OK! Now testing read of kernel __TEXT...", arch, route);
        KRWInfo info = krw_info();
        uint32_t m[2] = {0,0};
        int r = krw_kreadbuf(info.kernelBase, m, 8);
        SPLog(@"%@/r%d kread kernelBase r=%d %08x %08x (want cffaedfe)", arch, route, r, m[0], m[1]);

        NSInteger next = (idx + 1 < (NSInteger)cases.count) ? idx + 1 : 0;
        [[NSString stringWithFormat:@"%ld", (long)next]
            writeToFile:idxPath atomically:YES encoding:NSUTF8StringEncoding error:NULL];
        if (finished) finished(r==KRWStatusOK && m[0]==0xfeedfacf,
            [NSString stringWithFormat:@"%@/r%d: init OK, kread=%d [%08x %08x]", arch, route, r, m[0], m[1]]);
    });
}
