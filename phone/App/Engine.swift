import Foundation
import llama

struct Question: Codable, Identifiable {
    let say: String
    let on: String
    let rest: String
    let allowed: [String]
    let right: [String]
    var id: String { say }
}

struct Questions: Codable {
    let before: String
    let after: String
    let cases: [Question]

    static func load(_ url: URL) throws -> Questions {
        try JSONDecoder().decode(Questions.self, from: Data(contentsOf: url))
    }
}

struct Pick {
    let answer: String
    let seconds: Double
    let read: Int           // tokens of the question
    let reading: Double     // seconds spent reading it, the rest went into the answer
    let wrote: Int          // tokens of the answer
}

enum Way: String, CaseIterable {
    case gpu, cpu, cpuBig

    var title: String {
        switch self {
        case .gpu: return "Graphics chip"
        case .cpu: return "Processor, little memory"
        case .cpuBig: return "Processor, more memory"
        }
    }
}

struct EngineError: LocalizedError {
    let errorDescription: String?
    init(_ text: String) { errorDescription = text }
}

/// Runs the model. Use it from one thread at a time.
final class Engine {
    private let model: OpaquePointer
    private let context: OpaquePointer
    private let vocab: OpaquePointer
    private var start: [UInt8] = []         // the model's memory right after the instructions
    private var before = ""
    private let batch: Int = 512

    private static let backend: Void = { llama_backend_init() }()

    init(path: String, way: Way, threads: Int) throws {
        _ = Engine.backend
        var m = llama_model_default_params()
        m.use_extra_bufts = way == .cpuBig       // a faster copy of the model in memory, instead of reading it from the file
        var none: [ggml_backend_dev_t?] = [nil]
        let loaded: OpaquePointer? = none.withUnsafeMutableBufferPointer { list in
            if way == .gpu {
                m.n_gpu_layers = 999
            } else {
                m.n_gpu_layers = 0
                m.devices = list.baseAddress     // iOS stops graphics work behind other apps, so leave it out entirely
            }
            return llama_model_load_from_file(path, m)
        }
        guard let loaded else { throw EngineError("The model file didn't open. It may be incomplete.") }
        var c = llama_context_default_params()
        c.n_ctx = 4096
        c.n_batch = UInt32(batch)
        c.n_ubatch = UInt32(batch)
        c.n_seq_max = 1
        c.n_threads = Int32(threads)
        c.n_threads_batch = Int32(threads)
        c.offload_kqv = way == .gpu
        c.op_offload = way == .gpu
        guard let made = llama_init_from_model(loaded, c) else {
            llama_model_free(loaded)
            throw EngineError("There isn't enough memory for the model.")
        }
        model = loaded
        context = made
        vocab = llama_model_get_vocab(loaded)
    }

    deinit {
        llama_free(context)
        llama_model_free(model)
    }

    func use(threads: Int) {
        llama_set_n_threads(context, Int32(threads), Int32(threads))
    }

    /// Reads the instructions once and keeps the result. This model can't go back a few words, only to a saved point.
    func prepare(_ text: String) throws {
        if before == text { return }
        llama_memory_clear(llama_get_memory(context), true)
        try read(tokens(text))
        var kept = [UInt8](repeating: 0, count: llama_state_seq_get_size(context, 0))
        let written = llama_state_seq_get_data(context, &kept, kept.count, 0)
        guard written > 0 else { throw EngineError("The model's memory couldn't be saved.") }
        start = kept
        before = text
    }

    func pick(_ questions: Questions, say: String, rest: String, allowed: [String]) throws -> Pick {
        try prepare(questions.before)
        let began = DispatchTime.now().uptimeNanoseconds
        let memory = llama_get_memory(context)
        llama_memory_clear(memory, false)
        guard llama_state_seq_set_data(context, start, start.count, 0) > 0 else { throw EngineError("The model's memory couldn't be restored.") }
        let question = tokens("Request: \(say)\(rest)\(questions.after)")
        try read(question)
        let readDone = DispatchTime.now().uptimeNanoseconds

        guard let rules = llama_sampler_init_grammar(vocab, Engine.grammar(allowed), "root") else { throw EngineError("The answer list couldn't be used.") }
        defer { llama_sampler_free(rules) }
        var bytes: [UInt8] = []
        for n in 1...160 {
            let next = try choose(rules)
            if llama_vocab_is_eog(vocab, next) { break }
            llama_sampler_accept(rules, next)
            bytes += piece(next)
            if bytes.last == UInt8(ascii: "}"), let said = Engine.choice(bytes) {
                let end = DispatchTime.now().uptimeNanoseconds
                return Pick(answer: said, seconds: Double(end - began) / 1e9, read: question.count, reading: Double(readDone - began) / 1e9, wrote: n)
            }
            try read([next])
        }
        throw EngineError("No usable answer: \(String(decoding: bytes, as: UTF8.self))")
    }

    /// The likeliest next piece that still leads to an item on the list.
    private func choose(_ rules: UnsafeMutablePointer<llama_sampler>) throws -> llama_token {
        guard let logits = llama_get_logits_ith(context, -1) else { throw EngineError("The model gave no answer.") }
        let count = Int(llama_vocab_n_tokens(vocab))
        var best = 0
        for i in 1..<count where logits[i] > logits[best] { best = i }
        var one = [llama_token_data(id: llama_token(best), logit: logits[best], p: 0)]
        if Engine.allow(rules, &one) != nil { return llama_token(best) }
        var all = (0..<count).map { llama_token_data(id: llama_token($0), logit: logits[$0], p: 0) }
        guard let found = Engine.allow(rules, &all) else { throw EngineError("No item on the list fits.") }
        return found
    }

    private static func allow(_ rules: UnsafeMutablePointer<llama_sampler>, _ options: inout [llama_token_data]) -> llama_token? {
        options.withUnsafeMutableBufferPointer { p in
            var a = llama_token_data_array(data: p.baseAddress, size: p.count, selected: -1, sorted: false)
            llama_sampler_apply(rules, &a)
            var best: llama_token_data?
            for i in 0..<a.size where a.data[i].logit > -Float.infinity && a.data[i].logit > (best?.logit ?? -Float.infinity) { best = a.data[i] }
            return best?.id
        }
    }

    private func read(_ all: [llama_token]) throws {
        var at = 0
        while at < all.count {
            var part = Array(all[at..<min(at + batch, all.count)])
            let count = Int32(part.count)
            let result = part.withUnsafeMutableBufferPointer { llama_decode(context, llama_batch_get_one($0.baseAddress, count)) }
            guard result == 0 else { throw EngineError("The model stopped (code \(result)).") }
            at += part.count
        }
        llama_synchronize(context)
    }

    private func tokens(_ text: String) -> [llama_token] {
        let size = Int32(text.utf8.count)
        var out = [llama_token](repeating: 0, count: Int(size) + 8)
        let n = llama_tokenize(vocab, text, size, &out, Int32(out.count), false, true)
        return Array(out.prefix(Int(max(0, n))))
    }

    private func piece(_ token: llama_token) -> [UInt8] {
        var buffer = [CChar](repeating: 0, count: 256)
        let n = llama_token_to_piece(vocab, token, &buffer, Int32(buffer.count), 0, false)
        return buffer.prefix(Int(max(0, n))).map { UInt8(bitPattern: $0) }
    }

    /// {"choice": "one of the items"} and nothing else.
    static func grammar(_ allowed: [String]) -> String {
        let items = allowed.map { "\"" + literal(json($0)) + "\"" }.joined(separator: " | ")
        return "root ::= \"{\\\"choice\\\": \" (" + items + ") \"}\"\n"
    }

    private static func json(_ text: String) -> String {
        let e = JSONEncoder()
        e.outputFormatting = .withoutEscapingSlashes
        return (try? e.encode([text])).map { String(String(decoding: $0, as: UTF8.self).dropFirst().dropLast()) } ?? "\"\""
    }

    private static func literal(_ text: String) -> String {
        text.replacingOccurrences(of: "\\", with: "\\\\").replacingOccurrences(of: "\"", with: "\\\"")
    }

    private static func choice(_ bytes: [UInt8]) -> String? {
        (try? JSONDecoder().decode([String: String].self, from: Data(bytes)))?["choice"]
    }
}
