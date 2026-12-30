import SwiftUI

@main
struct PhonePickerTest: App {
    var body: some Scene { WindowGroup { Home() } }
}

struct Home: View {
    @StateObject private var tests = Tests()
    @StateObject private var download = Download()
    @State private var file = Files.model()
    @State private var way = Way.cpuBig

    var body: some View {
        NavigationStack {
            List {
                if !tests.trouble.isEmpty { Section { Text(tests.trouble).foregroundStyle(.red) } }
                model
                if let file {
                    speed(file)
                    behind(file)
                    Section {
                        NavigationLink("Try your own request") { Try(tests: tests, file: file) }
                    }
                    if !tests.speeds.isEmpty || tests.behind != nil {
                        Section { ShareLink("Send the results", item: tests.report) }
                    }
                }
            }
            .navigationTitle("Phone Picker")
            .safeAreaInset(edge: .bottom) { if !tests.busy.isEmpty { progress } }
        }
        .onAppear {
            download.done = { file = Files.model() }
            #if targetEnvironment(simulator)
            auto()
            #endif
        }
    }

    private var model: some View {
        Section("1. The model") {
            if file != nil {
                Label("On this iPhone", systemImage: "checkmark.circle.fill").foregroundStyle(.green)
            } else if download.part > 0 {
                VStack(alignment: .leading) {
                    Text("Part \(download.part) of \(Files.names.count). Keep the app open.")
                    ProgressView(value: download.share)
                }
            } else {
                Button("Download (2.7 GB)") { download.start() }
                Text("Use Wi-Fi. After this, nothing here needs the internet.").font(.footnote).foregroundStyle(.secondary)
                Button("I put the file in this app's folder") {
                    file = Files.model()
                    if file == nil { download.trouble = "There's no .gguf file in the folder yet. Look for Phone Picker in the Files app, under On My iPhone." }
                }
            }
            if !download.trouble.isEmpty { Text(download.trouble).foregroundStyle(.red) }
        }
    }

    private func speed(_ file: String) -> some View {
        Section("2. How fast is it?") {
            Text("It answers \(tests.questions.cases.count) questions about test screens. Keep the app open.").font(.subheadline)
            Button("Start the speed test") { tests.speed(file) }.disabled(!tests.busy.isEmpty)
            ForEach(tests.speeds) { s in
                VStack(alignment: .leading) {
                    Text(s.way).font(.subheadline).foregroundStyle(.secondary)
                    Text("\(s.average.short) seconds per pick").font(.headline)
                    Text("\(s.right) of \(s.picks) right · slowest \(s.slowest.short) s · \(s.memory.short) GB").font(.footnote)
                }
            }
        }
    }

    private func behind(_ file: String) -> some View {
        Section("3. Does it keep running?") {
            Text("Tap Start and wait until it says it's running. Then go to the Home Screen and use other apps for 10 minutes. Come back to see how it went. If iOS closed it, try again with less memory.").font(.subheadline)
            Picker("Memory", selection: $way) {
                Text("More, faster").tag(Way.cpuBig)
                Text("Little").tag(Way.cpu)
            }
            Button("Start the 10-minute test") { tests.stayAlive(file, way: way, minutes: 10) }.disabled(!tests.busy.isEmpty)
            if let b = tests.behind {
                let away = b.beats.filter(\.behind)
                VStack(alignment: .leading) {
                    Text(tests.outcome(b).firstUp).font(.headline)
                    Text("\(away.count) picks while another app was open").font(.footnote)
                }
            }
        }
    }

    private var progress: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Image(systemName: "hourglass")       // nothing that moves: it would slow the model down
                Text(tests.busy).font(.subheadline.bold()).fixedSize(horizontal: false, vertical: true)
                Spacer()
                Button("Stop") { tests.cancel() }
            }
            if !tests.last.isEmpty { Text(tests.last).font(.footnote).foregroundStyle(.secondary) }
        }
        .padding()
        .background(.regularMaterial)
    }

    #if targetEnvironment(simulator)
    /// Lets GitHub's Mac run the tests by itself.
    private func auto() {
        let o = UserDefaults.standard
        guard let file, let what = o.string(forKey: "auto") else { return }
        if what == "speed" { tests.speed(file, few: max(1, o.integer(forKey: "few"))) }
        if what == "behind" { tests.stayAlive(file, way: .cpu, minutes: o.double(forKey: "minutes")) }
    }
    #endif
}

/// One test screen as a list, and any request the user likes.
struct Try: View {
    @ObservedObject var tests: Tests
    let file: String
    @State private var chosen = 0
    @State private var say = ""

    var body: some View {
        let q = tests.questions.cases[chosen]
        List {
            Section("Screen") {
                Picker("App", selection: $chosen) {
                    ForEach(tests.questions.cases.indices, id: \.self) { i in
                        Text("\(tests.questions.cases[i].on) \(i + 1)").tag(i)
                    }
                }
                ForEach(q.allowed.filter { !["DONE", "ASK", "SCROLL"].contains($0) }, id: \.self) { item in
                    Text(item).font(.footnote).bold(item == tests.said?.answer).foregroundStyle(item == tests.said?.answer ? .green : .primary)
                }
            }
        }
        .navigationTitle("Try it")
        .safeAreaInset(edge: .bottom) {
            VStack(alignment: .leading) {
                if let p = tests.said { Text("\(p.answer), after \(p.seconds.short) s").font(.headline) }
                if !tests.trouble.isEmpty { Text(tests.trouble).foregroundStyle(.red) }
                HStack {
                    TextField("For example: \(q.say)", text: $say).textFieldStyle(.roundedBorder)
                    if tests.busy.isEmpty {
                        Button("Ask") { tests.ask(file, say.isEmpty ? q.say : say, on: q) }
                    } else {
                        ProgressView()
                    }
                }
            }
            .padding()
            .background(.regularMaterial)
        }
        .onChange(of: chosen) { tests.said = nil }
    }
}

extension String {
    var firstUp: String { prefix(1).uppercased() + dropFirst() }
}
