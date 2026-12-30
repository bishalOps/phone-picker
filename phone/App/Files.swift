import Foundation

/// Where the model file is, and getting it there.
enum Files {
    static let home = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
    static let from = "https://github.com/bishalOps/phone-picker/releases/download/model-1/"
    static let names = ["picker-4b-00001-of-00002.gguf", "picker-4b-00002-of-00002.gguf"]    // a download there can't be over 2 GB

    /// The file to open: one put there by hand, or the first of the downloaded parts once all of them are there.
    static func model() -> String? {
        if let given = UserDefaults.standard.string(forKey: "model") { return given }      // -model on the command line
        let all = ((try? FileManager.default.contentsOfDirectory(atPath: home.path)) ?? []).filter { $0.hasSuffix(".gguf") }.sorted()
        if names.allSatisfy(all.contains) { return home.appendingPathComponent(names[0]).path }
        return all.first { !$0.contains("-of-") }.map { home.appendingPathComponent($0).path }
    }
}

@MainActor
final class Download: NSObject, ObservableObject, URLSessionDownloadDelegate {
    @Published var part = 0             // 0 when nothing is on its way
    @Published var share = 0.0
    @Published var trouble = ""
    var done: () -> Void = {}
    private lazy var session = URLSession(configuration: .default, delegate: self, delegateQueue: nil)

    func start() {
        trouble = ""
        next()
    }

    private func next() {
        guard let i = Files.names.firstIndex(where: { !FileManager.default.fileExists(atPath: Files.home.appendingPathComponent($0).path) }) else {
            part = 0
            return done()
        }
        part = i + 1
        share = 0
        session.downloadTask(with: URL(string: Files.from + Files.names[i])!).resume()
    }

    nonisolated func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask, didWriteData: Int64, totalBytesWritten: Int64, totalBytesExpectedToWrite: Int64) {
        guard totalBytesExpectedToWrite > 0 else { return }
        let share = Double(totalBytesWritten) / Double(totalBytesExpectedToWrite)
        Task { @MainActor in if share - self.share > 0.002 || share == 1 { self.share = share } }
    }

    nonisolated func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask, didFinishDownloadingTo location: URL) {
        let code = (downloadTask.response as? HTTPURLResponse)?.statusCode ?? 0
        var problem = code == 200 ? "" : code == 404 ? "The model isn't up for download yet." : "The download failed (code \(code))."
        if problem.isEmpty, let name = downloadTask.originalRequest?.url?.lastPathComponent {
            var to = Files.home.appendingPathComponent(name)
            do {
                try FileManager.default.moveItem(at: location, to: to)
                var v = URLResourceValues()
                v.isExcludedFromBackup = true
                try? to.setResourceValues(v)
            } catch { problem = error.localizedDescription }
        }
        Task { @MainActor in
            if problem.isEmpty { self.next() } else { self.part = 0; self.trouble = problem }
        }
    }

    nonisolated func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        guard let error else { return }
        Task { @MainActor in self.part = 0; self.trouble = error.localizedDescription }
    }
}
