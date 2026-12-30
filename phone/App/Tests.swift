import AVFoundation
import SwiftUI
import UIKit

/// How one way of running the model did.
struct Speed: Codable, Identifiable {
    let way: String
    let threads: Int
    let picks: Int
    let right: Int
    let average: Double
    let slowest: Double
    let memory: Double
    var id: String { way }
}

/// One answer given during the test behind other apps.
struct Beat: Codable {
    let at: Double          // seconds since the start
    let seconds: Double
    let right: Bool
    let behind: Bool        // another app was open
    let memory: Double
    let heat: String
}

struct Behind: Codable {
    var way: String
    var minutes: Double
    var beats: [Beat] = []
    var ended: String?      // nothing here after a restart means iOS closed the app
}

/// Keeps the app running behind others by playing silence. The finished app stays awake through the board instead.
final class Awake {
    private var player: AVAudioPlayer?

    func start() throws {
        let session = AVAudioSession.sharedInstance()
        try session.setCategory(.playback, mode: .default, options: [.mixWithOthers])
        try session.setActive(true)
        let p = try AVAudioPlayer(data: Awake.silence)
        p.numberOfLoops = -1
        p.play()
        player = p
    }

    func stop() {
        player?.stop()
        player = nil
        try? AVAudioSession.sharedInstance().setActive(false)
    }

    private static let silence: Data = {
        let samples = 16_000
        var d = Data()
        func add(_ n: UInt32) { withUnsafeBytes(of: n.littleEndian) { d.append(contentsOf: $0) } }
        func short(_ n: UInt16) { withUnsafeBytes(of: n.littleEndian) { d.append(contentsOf: $0) } }
        d.append(contentsOf: "RIFF".utf8); add(UInt32(36 + samples * 2)); d.append(contentsOf: "WAVEfmt ".utf8)
        add(16); short(1); short(1); add(16_000); add(32_000); short(2); short(16)
        d.append(contentsOf: "data".utf8); add(UInt32(samples * 2)); d.append(Data(count: samples * 2))
        return d
    }()
}

/// Says whether another app is in front, from any thread.
final class Front {
    static let shared = Front()
    private let lock = NSLock()
    private var away = false

    private init() {
        for (name, value) in [(UIApplication.didEnterBackgroundNotification, true), (UIApplication.willEnterForegroundNotification, false)] {
            NotificationCenter.default.addObserver(forName: name, object: nil, queue: nil) { [weak self] _ in
                self?.lock.withLock { self?.away = value }
            }
        }
    }

    var isAway: Bool { lock.withLock { away } }
}

@MainActor
final class Tests: ObservableObject {
    @Published var busy = ""                // what it's doing now, empty when idle
    @Published var trouble = ""
    @Published var last = ""                // the newest answer
    @Published var speeds: [Speed] = []
    @Published var behind: Behind?
    @Published var said: Pick?

    let questions: Questions
    private let work = DispatchQueue(label: "model", qos: .userInitiated)
    private let store: URL
    private let stop = Flag()

    init() {
        let place = Bundle.main.url(forResource: "cases", withExtension: "json")!
        questions = try! Questions.load(place)
        store = Files.home.appendingPathComponent("results.json")
        _ = Front.shared
        if let d = try? Data(contentsOf: store), let old = try? JSONDecoder().decode(Saved.self, from: d) {
            speeds = old.speeds
            behind = old.behind
        }
        setvbuf(stdout, nil, _IOLBF, 0)
    }

    struct Saved: Codable { var speeds: [Speed]; var behind: Behind? }

    final class Flag {
        private let lock = NSLock()
        private var on = false
        var isOn: Bool {
            get { lock.withLock { on } }
            set { lock.withLock { on = newValue } }
        }
    }

    private func save() {
        try? JSONEncoder().encode(Saved(speeds: speeds, behind: behind)).write(to: store, options: .atomic)
    }

    func cancel() { stop.isOn = true }

    private func begin(_ text: String) {
        busy = text
        trouble = ""
        last = ""
        stop.isOn = false
        UIApplication.shared.isIdleTimerDisabled = true
    }

    private func finish(_ problem: String = "") {
        busy = ""
        trouble = problem
        UIApplication.shared.isIdleTimerDisabled = false
        save()
    }

    /// Which number of cores answers one question the quickest.
    private nonisolated static func best(_ engine: Engine, _ questions: Questions) throws -> Int {
        let q = questions.cases.max { $0.rest.count < $1.rest.count }!
        var best = (threads: 1, seconds: Double.infinity)
        #if targetEnvironment(simulator)
        let tries: Set = [1, 2]             // the simulator itself needs the rest of the Mac
        #else
        let tries: Set = [Device.fastCores, min(4, Device.cores), max(1, Device.cores)]
        #endif
        for n in tries.sorted() {
            engine.use(threads: n)
            let s = try engine.pick(questions, say: q.say, rest: q.rest, allowed: q.allowed).seconds
            if s < best.seconds { best = (n, s) }
            if s > 20 { break }             // slow enough: don't make the user wait for more of these
        }
        engine.use(threads: best.threads)
        return best.threads
    }

    /// All questions on the graphics chip, and some on the processor.
    func speed(_ file: String, few: Int = 8) {
        begin("Opening the model…")
        speeds = []
        let questions = questions, stop = stop
        work.async {
            var problem = ""
            for way in Way.allCases {
                #if targetEnvironment(simulator)
                if way == .gpu { continue }
                #endif
                if stop.isOn { break }
                do {
                    try autoreleasepool {
                        self.tell("\(way.title): opening the model…")
                        let engine = try Engine(path: file, way: way, threads: Device.fastCores)
                        try engine.prepare(questions.before)
                        let threads = way == .gpu ? Device.fastCores : try Tests.best(engine, questions)
                        // The screens of real size sit among the others, so take them evenly.
                        let some = way == .gpu ? questions.cases : Array(questions.cases.prefix(few))
                        var times: [Double] = [], right = 0
                        let began = Date()
                        for (n, q) in some.enumerated() where !stop.isOn {
                            if times.count > 1, Date().timeIntervalSince(began) > 90 { break }
                            self.tell("\(way.title): question \(n + 1) of \(some.count)")
                            let p = try engine.pick(questions, say: q.say, rest: q.rest, allowed: q.allowed)
                            times.append(p.seconds)
                            let ok = q.right.contains(p.answer)
                            right += ok ? 1 : 0
                            self.show(q, p, ok)
                        }
                        guard !times.isEmpty else { return }
                        let result = Speed(way: way.title, threads: threads, picks: times.count, right: right,
                                           average: times.reduce(0, +) / Double(times.count), slowest: times.max()!, memory: Device.memory)
                        DispatchQueue.main.async { self.speeds.append(result); self.save() }
                    }
                } catch {
                    problem = "\(way.title): \(error.localizedDescription)"
                }
            }
            DispatchQueue.main.async { self.finish(problem) }
        }
    }

    /// Answers a question every few seconds while other apps are open.
    func stayAlive(_ file: String, way: Way, minutes: Double) {
        begin("Opening the model…")
        behind = Behind(way: way.title, minutes: minutes)
        save()
        let questions = questions, stop = stop
        let awake = Awake()
        do { try awake.start() } catch {
            print("AWAKE", error)
            behind = nil
            return finish("iOS didn't let the app stay awake: \(error.localizedDescription)")
        }
        work.async {
            var problem = ""
            do {
                let engine = try Engine(path: file, way: way, threads: Device.fastCores)
                try engine.prepare(questions.before)
                _ = try Tests.best(engine, questions)
                self.tell("Running. Go to the Home Screen now and use other apps.")
                let began = Date()
                var n = 0
                while Date().timeIntervalSince(began) < minutes * 60, !stop.isOn {
                    let q = questions.cases[n % questions.cases.count]
                    n += 1
                    let away = Front.shared.isAway
                    let p = try engine.pick(questions, say: q.say, rest: q.rest, allowed: q.allowed)
                    let ok = q.right.contains(p.answer)
                    let beat = Beat(at: Date().timeIntervalSince(began), seconds: p.seconds, right: ok, behind: away && Front.shared.isAway,
                                    memory: Device.memory, heat: Device.heat)
                    DispatchQueue.main.async { self.behind?.beats.append(beat); self.save() }
                    self.show(q, p, ok)
                    Thread.sleep(forTimeInterval: 3)        // about what a tap and the next look take
                }
            } catch {
                problem = error.localizedDescription
            }
            DispatchQueue.main.async {
                awake.stop()
                self.behind?.ended = !problem.isEmpty ? "error" : stop.isOn ? "stopped" : "finished"
                self.finish(problem)
            }
        }
    }

    /// The user's own request on one of the screens.
    func ask(_ file: String, _ say: String, on q: Question) {
        begin("Thinking…")
        said = nil
        let questions = questions
        work.async {
            var problem = ""
            do {
                #if targetEnvironment(simulator)
                let way = Way.cpu
                #else
                let way = Way.gpu
                #endif
                let engine = try Engine(path: file, way: way, threads: Device.fastCores)
                let p = try engine.pick(questions, say: say, rest: q.rest, allowed: q.allowed)
                DispatchQueue.main.async { self.said = p }
            } catch { problem = error.localizedDescription }
            DispatchQueue.main.async { self.finish(problem) }
        }
    }

    private nonisolated func tell(_ text: String) { DispatchQueue.main.async { self.busy = text } }

    private nonisolated func show(_ q: Question, _ p: Pick, _ ok: Bool) {
        let line = "\(ok ? "✓" : "✗") \(q.say) → \(p.answer) (\(p.seconds.short) s)"
        print("PICK", ok ? 1 : 0, p.seconds.short, p.read, p.reading.short, p.wrote, Front.shared.isAway ? "behind" : "front", "|", q.say, "|", p.answer)
        DispatchQueue.main.async { self.last = line }
    }

    /// Everything in a few lines, to send on.
    var report: String {
        var lines = ["Phone Picker test, \(Device.model), iOS \(UIDevice.current.systemVersion), \(ProcessInfo.processInfo.physicalMemory / 1_000_000_000) GB memory, graphics chip behind other apps: \(Device.graphicsBehind)"]
        for s in speeds {
            lines.append("\(s.way): \(s.average.short) s per pick, slowest \(s.slowest.short) s, \(s.right) of \(s.picks) right, \(s.memory.short) GB, \(s.threads) cores")
        }
        if let b = behind {
            let away = b.beats.filter(\.behind)
            lines.append("Behind other apps (\(b.way)): \(outcome(b))")
            if !away.isEmpty {
                let t = away.map(\.seconds)
                lines.append("  \(away.count) picks behind, \((t.reduce(0, +) / Double(t.count)).short) s each, slowest \(t.max()!.short) s, \(away.filter(\.right).count) right, up to \(away.map(\.memory).max()!.short) GB, \(away.last!.heat)")
            }
            let here = b.beats.filter { !$0.behind }.map(\.seconds)
            if !here.isEmpty { lines.append("  \(here.count) picks in front, \((here.reduce(0, +) / Double(here.count)).short) s each") }
        }
        if !trouble.isEmpty { lines.append("Problem: \(trouble)") }
        return lines.joined(separator: "\n")
    }

    func outcome(_ b: Behind) -> String {
        let minutes = (b.beats.last?.at ?? 0) / 60
        if b.ended == nil && busy.isEmpty { return "iOS closed the app after \(minutes.short) minutes" }
        switch b.ended {
        case "finished": return "kept running for all \(b.minutes.short) minutes"
        case "stopped": return "stopped by you after \(minutes.short) minutes"
        case "error": return "stopped with a problem after \(minutes.short) minutes"
        default: return "running, \(minutes.short) minutes so far"
        }
    }
}

extension Double {
    var short: String { String(format: "%.1f", self) }
}
