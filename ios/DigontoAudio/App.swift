import SwiftUI
import UIKit
import AVFoundation

// Digonto Audio for iPhone and iPad: a voice and sound recorder. Record (also with the screen off), pause,
// play back, trim, rename, share and delete. Recordings are .m4a files in the app's folder, seen in the
// Files app under On My iPhone › Digonto Audio. No internet.

enum Dg {
    /// cards and bars: white in light mode, dark plum in dark mode
    static let card = dyn(0xFFFFFF, 0x221A36)
    static let wineFixed = Color(red: 0x8A / 255, green: 0x21 / 255, blue: 0x50 / 255)
    /// a colour that follows the device: light-mode value, dark-mode value
    static func dyn(_ light: UInt32, _ dark: UInt32) -> Color {
        func c(_ v: UInt32) -> UIColor { UIColor(red: CGFloat((v >> 16) & 255) / 255, green: CGFloat((v >> 8) & 255) / 255, blue: CGFloat(v & 255) / 255, alpha: 1) }
        return Color(UIColor { $0.userInterfaceStyle == .dark ? c(dark) : c(light) })
    }
    static let night = Color(red: 0x1D / 255, green: 0x15 / 255, blue: 0x48 / 255)
    static let plum = Color(red: 0x4A / 255, green: 0x1F / 255, blue: 0x6E / 255)
    static let wine = dyn(0x8A2150, 0xFF8FA8)      // text/icons: wine in light, soft rose in dark
    static let ink = dyn(0x1B1040, 0xF3EEFA)
    static let soft = dyn(0x8A7FA6, 0xA99FC4)
    static let paper = dyn(0xF6F2FA, 0x2B2240)
    static let rose = Color(red: 1, green: 0x6F / 255, blue: 0x8E / 255)
    static let amber = Color(red: 1, green: 0xB0 / 255, blue: 0x5A / 255)
    static let deep = dyn(0x2A1241, 0xFFFFFF)
    static let dusk = LinearGradient(colors: [night, plum, wineFixed], startPoint: .topLeading, endPoint: .bottomTrailing)
    static let main = LinearGradient(colors: [rose, amber], startPoint: .leading, endPoint: .trailing)
}

func clock(_ t: TimeInterval) -> String {
    let s = Int(t.rounded(.down))
    return s >= 3600 ? String(format: "%d:%02d:%02d", s / 3600, s % 3600 / 60, s % 60) : String(format: "%d:%02d", s / 60, s % 60)
}

struct Recording: Identifiable, Hashable {
    let url: URL
    let date: Date
    let length: TimeInterval
    var id: String { url.path }
    var name: String { url.deletingPathExtension().lastPathComponent }
}

final class Recorder: NSObject, ObservableObject, AVAudioPlayerDelegate {
    @Published var items: [Recording] = []
    @Published var recording = false
    @Published var paused = false
    @Published var elapsed: TimeInterval = 0
    @Published var level: Float = 0
    @Published var playing: Recording?
    @Published var position: TimeInterval = 0
    @Published var denied = false
    private var rec: AVAudioRecorder?
    private var player: AVAudioPlayer?
    private var timer: Timer?
    let folder = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]

    override init() { super.init(); reload() }

    func reload() {
        let fm = FileManager.default
        let files = (try? fm.contentsOfDirectory(at: folder, includingPropertiesForKeys: [.creationDateKey])) ?? []
        items = files.filter { ["m4a", "wav", "mp3", "aac", "caf"].contains($0.pathExtension.lowercased()) }.map { u in
            let d = (try? u.resourceValues(forKeys: [.creationDateKey]).creationDate) ?? .distantPast
            let len = (try? AVAudioPlayer(contentsOf: u).duration) ?? 0
            return Recording(url: u, date: d, length: len)
        }.sorted { $0.date > $1.date }
    }

    // MARK: recording
    func start() {
        stopPlaying()
        AVAudioApplication.requestRecordPermission { ok in
            DispatchQueue.main.async {
                guard ok else { self.denied = true; return }
                self.begin()
            }
        }
    }

    private func begin() {
        let s = AVAudioSession.sharedInstance()
        try? s.setCategory(.playAndRecord, mode: .default, options: [.defaultToSpeaker, .allowBluetooth])
        try? s.setActive(true)
        let f = DateFormatter(); f.dateFormat = "yyyy-MM-dd HH.mm.ss"
        let url = folder.appendingPathComponent("Recording \(f.string(from: Date())).m4a")
        let settings: [String: Any] = [AVFormatIDKey: kAudioFormatMPEG4AAC, AVSampleRateKey: 44100, AVNumberOfChannelsKey: 1,
                                       AVEncoderAudioQualityKey: AVAudioQuality.high.rawValue]
        guard let r = try? AVAudioRecorder(url: url, settings: settings) else { return }
        r.isMeteringEnabled = true
        r.record()
        rec = r; recording = true; paused = false; elapsed = 0
        timer = Timer.scheduledTimer(withTimeInterval: 0.1, repeats: true) { [weak self] _ in
            guard let self, let r = self.rec else { return }
            r.updateMeters()
            self.elapsed = r.currentTime
            self.level = max(0, (r.averagePower(forChannel: 0) + 50) / 50)
        }
    }

    func pauseResume() {
        guard let r = rec else { return }
        if paused { r.record() } else { r.pause() }
        paused.toggle()
    }

    func stop() {
        rec?.stop(); rec = nil
        timer?.invalidate(); timer = nil
        recording = false; paused = false; level = 0
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        reload()
    }

    // MARK: playing
    func play(_ r: Recording) {
        if playing == r, let p = player { if p.isPlaying { p.pause() } else { p.play() }; objectWillChange.send(); return }
        stopPlaying()
        try? AVAudioSession.sharedInstance().setCategory(.playback)
        try? AVAudioSession.sharedInstance().setActive(true)
        guard let p = try? AVAudioPlayer(contentsOf: r.url) else { return }
        p.delegate = self
        p.play()
        player = p; playing = r
        timer = Timer.scheduledTimer(withTimeInterval: 0.2, repeats: true) { [weak self] _ in self?.position = self?.player?.currentTime ?? 0 }
    }

    var isPlaying: Bool { player?.isPlaying == true }

    func seek(_ t: TimeInterval) { player?.currentTime = t; position = t }

    func stopPlaying() {
        player?.stop(); player = nil; playing = nil; position = 0
        if !recording { timer?.invalidate(); timer = nil }
    }

    func audioPlayerDidFinishPlaying(_ p: AVAudioPlayer, successfully: Bool) { DispatchQueue.main.async { self.stopPlaying() } }

    // MARK: files
    func rename(_ r: Recording, to name: String) {
        let clean = name.replacingOccurrences(of: "[/\\\\:*?\"<>|]", with: " ", options: .regularExpression).trimmingCharacters(in: .whitespaces)
        guard !clean.isEmpty else { return }
        var u = folder.appendingPathComponent(clean).appendingPathExtension(r.url.pathExtension)
        var k = 2
        while FileManager.default.fileExists(atPath: u.path) { u = folder.appendingPathComponent("\(clean) (\(k))").appendingPathExtension(r.url.pathExtension); k += 1 }
        if playing == r { stopPlaying() }
        try? FileManager.default.moveItem(at: r.url, to: u)
        reload()
    }

    func delete(_ r: Recording) {
        if playing == r { stopPlaying() }
        try? FileManager.default.removeItem(at: r.url)
        reload()
    }

    /** keep only from..to, as a new file next to the old one */
    func trim(_ r: Recording, from: TimeInterval, to: TimeInterval, done: @escaping (Bool) -> Void) {
        let asset = AVURLAsset(url: r.url)
        guard let ex = AVAssetExportSession(asset: asset, presetName: AVAssetExportPresetAppleM4A) else { done(false); return }
        var out = folder.appendingPathComponent(r.name + " (trimmed).m4a")
        var k = 2
        while FileManager.default.fileExists(atPath: out.path) { out = folder.appendingPathComponent(r.name + " (trimmed \(k)).m4a"); k += 1 }
        ex.outputURL = out
        ex.outputFileType = .m4a
        ex.timeRange = CMTimeRange(start: CMTime(seconds: from, preferredTimescale: 600), end: CMTime(seconds: to, preferredTimescale: 600))
        ex.exportAsynchronously {
            DispatchQueue.main.async { self.reload(); done(ex.status == .completed) }
        }
    }
}

@main
struct DigontoAudioApp: App {
    @StateObject private var rec = Recorder()
    var body: some Scene {
        WindowGroup {
            OpeningHost(title: "Digonto Audio") {
     HomeView().environmentObject(rec).tint(Dg.wine) 
            }
        }
    }
}

struct HomeView: View {
    @EnvironmentObject var rec: Recorder
    @State private var renaming: Recording?
    @State private var newName = ""
    @State private var trimming: Recording?

    var body: some View {
        VStack(spacing: 0) {
            VStack(alignment: .leading, spacing: 2) {
                Text("Digonto Audio").font(.title2.bold()).foregroundStyle(.white)
                Text("Record voice and sound - offline").font(.caption).foregroundStyle(.white.opacity(0.75))
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, 18).padding(.vertical, 14)
            .background(Dg.dusk)

            List {
                if rec.items.isEmpty {
                    Text("Your recordings show up here.").foregroundStyle(Dg.soft).listRowBackground(Color.clear)
                }
                ForEach(rec.items) { r in row(r) }
            }
            .listStyle(.plain)
            .refreshable { rec.reload() }

            recordBar
        }
        .background(Dg.paper)
        .alert("Rename", isPresented: Binding(get: { renaming != nil }, set: { if !$0 { renaming = nil } })) {
            TextField("Name", text: $newName)
            Button("Rename") { if let r = renaming { rec.rename(r, to: newName) }; renaming = nil }
            Button("Cancel", role: .cancel) { renaming = nil }
        }
        .alert("Microphone is off", isPresented: $rec.denied) {
            Button("Open Settings") { if let u = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(u) } }
            Button("Cancel", role: .cancel) {}
        } message: { Text("Allow the microphone for Digonto Audio in Settings to record.") }
        .sheet(item: $trimming) { r in TrimView(rec: r).environmentObject(rec) }
    }

    private func row(_ r: Recording) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Button { rec.play(r) } label: {
                    Image(systemName: rec.playing == r && rec.isPlaying ? "pause.circle.fill" : "play.circle.fill")
                        .font(.system(size: 34)).foregroundStyle(Dg.wine)
                }.buttonStyle(.plain)
                VStack(alignment: .leading, spacing: 2) {
                    Text(r.name).font(.headline).foregroundStyle(Dg.ink).lineLimit(1)
                    Text("\(clock(r.length)) · \(r.date.formatted(date: .abbreviated, time: .shortened))").font(.caption).foregroundStyle(Dg.soft)
                }
                Spacer()
                Menu {
                    ShareLink(item: r.url) { Label("Share", systemImage: "square.and.arrow.up") }
                    Button { newName = r.name; renaming = r } label: { Label("Rename", systemImage: "pencil") }
                    Button { trimming = r } label: { Label("Trim", systemImage: "scissors") }
                    Button(role: .destructive) { rec.delete(r) } label: { Label("Delete", systemImage: "trash") }
                } label: { Image(systemName: "ellipsis").padding(10).foregroundStyle(Dg.soft) }
            }
            if rec.playing == r {
                Slider(value: Binding(get: { rec.position }, set: { rec.seek($0) }), in: 0...max(r.length, 0.1))
                HStack { Text(clock(rec.position)); Spacer(); Text(clock(r.length)) }.font(.caption2).foregroundStyle(Dg.soft)
            }
        }
        .padding(.vertical, 4)
        .swipeActions { Button(role: .destructive) { rec.delete(r) } label: { Label("Delete", systemImage: "trash") } }
    }

    private var recordBar: some View {
        VStack(spacing: 10) {
            if rec.recording {
                Text(clock(rec.elapsed)).font(.system(size: 34, weight: .semibold, design: .rounded)).foregroundStyle(.white).monospacedDigit()
                GeometryReader { g in
                    Capsule().fill(Color.white.opacity(0.15))
                        .overlay(alignment: .leading) { Capsule().fill(Dg.main).frame(width: g.size.width * CGFloat(rec.paused ? 0 : rec.level)) }
                }.frame(height: 8).animation(.linear(duration: 0.1), value: rec.level)
            }
            HStack(spacing: 28) {
                if rec.recording {
                    Button { rec.pauseResume() } label: {
                        Image(systemName: rec.paused ? "record.circle" : "pause.fill").font(.title2).foregroundStyle(.white)
                            .frame(width: 56, height: 56).background(Color.white.opacity(0.15)).clipShape(Circle())
                    }
                }
                Button { rec.recording ? rec.stop() : rec.start() } label: {
                    Image(systemName: rec.recording ? "stop.fill" : "mic.fill").font(.title).foregroundStyle(.white)
                        .frame(width: 76, height: 76).background(Dg.main).clipShape(Circle()).shadow(radius: 6)
                }
            }
            Text(rec.recording ? (rec.paused ? "Paused" : "Recording - keeps going with the screen off") : "Tap to record")
                .font(.caption).foregroundStyle(.white.opacity(0.8))
        }
        .padding(.horizontal, 24).padding(.vertical, 18)
        .frame(maxWidth: .infinity)
        .background(Dg.dusk)
    }
}

struct TrimView: View {
    @EnvironmentObject var rec: Recorder
    @Environment(\.dismiss) private var dismiss
    let rec_: Recording
    @State private var from: TimeInterval = 0
    @State private var to: TimeInterval = 0
    @State private var working = false
    @State private var failed = false

    init(rec: Recording) { rec_ = rec; _to = State(initialValue: rec.length) }

    var body: some View {
        NavigationStack {
            Form {
                Section("Keep from \(clock(from)) to \(clock(to)) (\(clock(to - from)))") {
                    VStack(alignment: .leading) {
                        Text("Start").font(.caption).foregroundStyle(Dg.soft)
                        Slider(value: $from, in: 0...max(rec_.length, 0.1), onEditingChanged: { e in if !e { rec.seek(from) } })
                            .onChange(of: from) { _, v in if v > to - 0.5 { from = max(0, to - 0.5) } }
                    }
                    VStack(alignment: .leading) {
                        Text("End").font(.caption).foregroundStyle(Dg.soft)
                        Slider(value: $to, in: 0...max(rec_.length, 0.1))
                            .onChange(of: to) { _, v in if v < from + 0.5 { to = min(rec_.length, from + 0.5) } }
                    }
                }
                Section {
                    Button("Listen from the start point") { rec.play(rec_); rec.seek(from) }
                    Text("The trimmed part is saved as a new recording; the original stays.").font(.footnote).foregroundStyle(Dg.soft)
                }
            }
            .navigationTitle(rec_.name)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button(working ? "Saving…" : "Save") {
                        working = true
                        rec.stopPlaying()
                        rec.trim(rec_, from: from, to: to) { ok in working = false; if ok { dismiss() } else { failed = true } }
                    }.disabled(working)
                }
            }
            .alert("Could not trim this recording", isPresented: $failed) { Button("OK") {} }
        }
    }
}
