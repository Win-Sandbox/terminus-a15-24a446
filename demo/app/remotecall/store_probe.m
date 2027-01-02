// Route-3 carrier test with read gate bypassed and relaxed restore.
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
        // { route, readMode } -> 4 = clone-copy + normal loadModel; 1 = pure direct precompiled.
        NSArray<NSArray *> *cases = @[
            @[ @4, @1 ],   // case 1: r3 clone-copy + prime-only (no cache freeze) + gate bypass
            @[ @4, @2 ],   // case 2: r3 clone-copy + relaxed restore + gate bypass
            @[ @1, @1 ],   // case 3: pure direct + prime-only + gate bypass
            @[ @1, @2 ],   // case 4: pure direct + relaxed restore + gate bypass
        ];
        NSString *idxPath = [NSHomeDirectory()
            stringByAppendingPathComponent:@"Documents/r3_case_idx.txt"];
        NSInteger idx = [[NSString stringWithContentsOfFile:idxPath
                          encoding:NSUTF8StringEncoding error:NULL] integerValue];
        if (idx < 0 || idx >= (NSInteger)cases.count) idx = 0;
        int route = [cases[idx][0] intValue];
        int mode = [cases[idx][1] intValue];

        NSString *opt = [NSHomeDirectory()
            stringByAppendingPathComponent:@"Documents/enable_a15_krw_io"];
        [@"1" writeToFile:opt atomically:YES encoding:NSUTF8StringEncoding error:NULL];

        krw_probe_override_sink(0, 0);
        krw_probe_set_clone_arch("h12g");
        krw_probe_override_carrier_route(route);
        krw_probe_override_read_mode(mode);
        krw_probe_bypass_read_gate(1);

        SPLog(@"=== CASE %ld/%lu route=%d mode=%d (gate bypass ON) ===",
              (long)idx+1, (unsigned long)cases.count, route, mode);
        int st = krw_is_ready() ? KRWStatusOK : krw_init(^(NSString *l) { SPLog(@"%@", l); });
        if (st != KRWStatusOK) {
            NSString *m = [NSString stringWithFormat:@"r%d/m%d init failed: %@", route, mode, krw_last_error()];
            SPLog(@"%@", m);
            NSInteger next = (idx+1 < (NSInteger)cases.count) ? idx+1 : 0;
            [[NSString stringWithFormat:@"%ld", (long)next]
                writeToFile:idxPath atomically:YES encoding:NSUTF8StringEncoding error:NULL];
            if (finished) finished(NO, m);
            return;
        }

        KRWInfo info = krw_info();
        // Read __TEXT start (Mach-O magic 0xfeedfacf) and __DATA start
        uint64_t addrs[2] = { info.kernelBase, info.kernelBase + 0x3cdc000 };
        uint64_t vals[2] = {0,0};
        int rs[2];
        for (int i=0;i<2;i++) {
            rs[i] = krw_kreadbuf(addrs[i], &vals[i], 8);
            SPLog(@"READ addr=%#llx r=%d val=%#llx err=%@", addrs[i], rs[i], vals[i], krw_last_error());
        }
        NSInteger next = (idx+1 < (NSInteger)cases.count) ? idx+1 : 0;
        [[NSString stringWithFormat:@"%ld", (long)next]
            writeToFile:idxPath atomically:YES encoding:NSUTF8StringEncoding error:NULL];
        BOOL ok = (rs[0]==KRWStatusOK && vals[0]!=0);
        NSString *summary = [NSString stringWithFormat:@"r%d/m%d: init OK, read1 r=%d val=%#llx (want ...facf)",
                             route, mode, rs[0], vals[0]];
        if (finished) finished(ok, summary);
    });
}
