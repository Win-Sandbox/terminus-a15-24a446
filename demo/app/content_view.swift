import SwiftUI
import UIKit

struct ContentView: View {
    private enum Phase: Int {
        case idle = 0
        case kaslr = 1
        case exploit = 2
        case find = 3
        case remote = 4        // remotecall'ing... (1/3)
        case done = 5
        case failed = 6
        case remote2 = 7       // remotecall'ing... (2/3)
        case remote3 = 8       // remotecall'ing... (3/3)
    }

    @State private var phase: Phase = .idle
    @State private var probeSummary: String = ""
    @State private var consoleText: String = ""
    @State private var consoleOpen: Bool = true

    private let consoleTimer = Timer.publish(every: 0.4, on: .main, in: .common)
        .autoconnect()

    private var title: String {
        switch phase {
        case .idle: return "do it"
        case .failed: return "failed — reboot and try again"
        case .kaslr: return "defeating kASLR..."
        case .exploit: return "running exploit..."
        case .find: return "finding SpringBoard..."
        case .remote: return "remotecalling... (1/3)"
        case .remote2: return "remotecalling... (2/3)"
        case .remote3: return "remotecalling... (3/3)"
        case .done: return "done!"
        }
    }

    private var isEnabled: Bool {
        phase == .idle || phase == .done || phase == .failed
    }

    private var isBlue: Bool {
        phase == .idle || phase == .done
    }

    var body: some View {
        VStack {
            Spacer()
            Button(action: run) {
                Text(title)
                    .foregroundColor(isBlue ? .blue : .primary)
            }
            .buttonStyle(.plain)
            .disabled(!isEnabled)
            Button(action: runProbe) {
                Text("layout probe")
                    .foregroundColor(isEnabled ? .orange : .secondary)
            }
            .buttonStyle(.plain)
            .disabled(!isEnabled)
            Button(action: runSelfTest) {
                Text("self test")
                    .foregroundColor(isEnabled ? .green : .secondary)
            }
            .buttonStyle(.plain)
            .disabled(!isEnabled)
            Button(action: runStore) {
                Text("store")
                    .foregroundColor(isEnabled ? .purple : .secondary)
            }
            .buttonStyle(.plain)
            .disabled(!isEnabled)
            Button(action: runStats) {
                Text("stats")
                    .foregroundColor(isEnabled ? .teal : .secondary)
            }
            .buttonStyle(.plain)
            .disabled(!isEnabled)
            if !probeSummary.isEmpty {
                Text(probeSummary)
                    .font(.footnote)
                    .multilineTextAlignment(.center)
                    .padding(.horizontal)
            }
            Spacer()
        }
        .navigationTitle("Demo")
        .navigationBarTitleDisplayMode(.inline)
        .safeAreaInset(edge: .bottom) {
            if consoleOpen {
                VStack(alignment: .leading, spacing: 0) {
                    HStack {
                        Text("log")
                            .font(.caption2.monospaced())
                            .foregroundColor(.secondary)
                        Spacer()
                        Button("clear") { consoleText = "" }
                            .font(.caption2)
                        Button("hide") { consoleOpen = false }
                            .font(.caption2)
                    }
                    .padding(.horizontal, 8)
                    .padding(.vertical, 4)

                    ScrollViewReader { proxy in
                        ScrollView {
                            Text(consoleText.isEmpty ? "(idle)" : consoleText)
                                .font(.system(size: 9, design: .monospaced))
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .padding(6)
                                .id("tail")
                        }
                        .frame(height: 240)
                        .background(Color.black.opacity(0.85))
                        .onChange(of: consoleText) { _ in
                            proxy.scrollTo("tail", anchor: .bottom)
                        }
                    }
                }
                .background(.ultraThinMaterial)
            } else {
                Button("show log") { consoleOpen = true }
                    .font(.caption2)
            }
        }
        .onReceive(consoleTimer) { _ in
            guard consoleOpen else { return }
            let tail = LayoutProbeTail(300)
            if tail != consoleText { consoleText = tail }
        }
        .onAppear {
            if CommandLine.arguments.contains("--auto-run") {
                // Give the first frame a moment to render before starting.
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) {
                    run()
                }
            }
        }
    }

    private func runStore() {
        guard isEnabled else { return }
        probeSummary = "store probe..."
        StoreProbeStart { ok, summary in
            DispatchQueue.main.async {
                probeSummary = (ok ? "store: " : "store partial: ") + (summary ?? "")
            }
        }
    }

    private func runStats() {
        guard isEnabled else { return }
        probeSummary = "stats dump..."
        LayoutStatsDumpStart { ok, summary in
            DispatchQueue.main.async {
                probeSummary = (ok ? "stats: " : "stats partial: ") + summary
            }
        }
    }

    private func runSelfTest() {
        guard isEnabled else { return }
        probeSummary = "self test..."
        UIApplication.shared.isIdleTimerDisabled = true
        LayoutSelfTestStart { ok, summary in
            DispatchQueue.main.async {
                UIApplication.shared.isIdleTimerDisabled = false
                probeSummary = (ok ? "self test: " : "self test partial: ") + summary
            }
        }
    }

    private func runProbe() {
        guard isEnabled else { return }
        probeSummary = "probing..."
        UIApplication.shared.isIdleTimerDisabled = true
        LayoutProbeStart { ok, summary in
            DispatchQueue.main.async {
                UIApplication.shared.isIdleTimerDisabled = false
                probeSummary = (ok ? "probe: " : "probe partial: ") + summary
            }
        }
    }

    private func run() {
        guard isEnabled else { return }
        phase = .kaslr
        // Long exploit phases: keep the display from sleeping mid-run.
        UIApplication.shared.isIdleTimerDisabled = true
        RemoteCallRun { newPhase in
            DispatchQueue.main.async {
                if let mapped = Phase(rawValue: Int(newPhase.rawValue)) {
                    phase = mapped
                    if mapped == .failed {
                        UIApplication.shared.isIdleTimerDisabled = false
                    } else if mapped == .done {
                        // Drop to the Home Screen so the SpringBoard overlay
                        // is what remains on screen, then exit the app.
                        DispatchQueue.main.asyncAfter(deadline: .now() + 1) {
                            UIApplication.shared.perform(
                                NSSelectorFromString("suspend"))
                            DispatchQueue.main.asyncAfter(
                                deadline: .now() + 0.5) {
                                exit(0)
                            }
                        }
                    }
                }
            }
        }
    }
}
