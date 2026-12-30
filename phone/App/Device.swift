import BackgroundTasks
import Foundation

/// Small facts about the phone that decide whether the model may keep running.
enum Device {
    static var model: String {
        var info = utsname()
        uname(&info)
        return withUnsafeBytes(of: &info.machine) { String(decoding: $0.prefix { $0 != 0 }, as: UTF8.self) }
    }

    /// Memory that counts against this app, in GB.
    static var memory: Double {
        var info = task_vm_info_data_t()
        var count = mach_msg_type_number_t(MemoryLayout<task_vm_info_data_t>.size / MemoryLayout<natural_t>.size)
        let ok = withUnsafeMutablePointer(to: &info) { p in
            p.withMemoryRebound(to: integer_t.self, capacity: Int(count)) { task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), $0, &count) }
        }
        return ok == KERN_SUCCESS ? Double(info.phys_footprint) / 1e9 : 0
    }

    static var heat: String {
        switch ProcessInfo.processInfo.thermalState {
        case .nominal: return "cool"
        case .fair: return "warm"
        case .serious: return "hot"
        case .critical: return "very hot"
        @unknown default: return "unknown"
        }
    }

    /// Whether this iPhone could let an app use the graphics chip behind other apps, which would be much faster.
    static var graphicsBehind: String {
        if #available(iOS 26.0, *) { return BGTaskScheduler.supportedResources.contains(.gpu) ? "yes" : "no" }
        return "no"
    }

    static func number(_ name: String) -> Int? {
        var value: Int32 = 0
        var size = MemoryLayout<Int32>.size
        return sysctlbyname(name, &value, &size, nil, 0) == 0 ? Int(value) : nil
    }

    static var fastCores: Int { number("hw.perflevel0.physicalcpu") ?? 2 }
    static var cores: Int { ProcessInfo.processInfo.processorCount }
}
