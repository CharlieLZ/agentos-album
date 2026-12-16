import Foundation
import Photos
import SwiftUI
import Darwin

@MainActor
final class PhotoSyncManager: ObservableObject {
    @Published var deviceLabel: String {
        didSet { UserDefaults.standard.set(deviceLabel, forKey: "agentos_label") }
    }
    @Published var serverUrl: String {
        didSet { UserDefaults.standard.set(serverUrl, forKey: "agentos_server_url") }
    }
    @Published var token: String {
        didSet { UserDefaults.standard.set(token, forKey: "agentos_token") }
    }

    @Published var macConnected = false
    @Published var macHost = ""
    @Published var photoAuthStatus: PHAuthorizationStatus = PHPhotoLibrary.authorizationStatus(for: .readWrite)

    @Published var syncing = false
    @Published var scannedTotal = 0
    @Published var syncedTotal = 0
    @Published var pendingRemaining = 0
    @Published var statusMessage = "连上家里 Wi-Fi，点一键同步即可自动备份全部 iPhone 照片到 Mac"
    @Published var macStats: MacAlbumStats?

    @Published var messages: [ChatBubbleItem] = [
        ChatBubbleItem(
            role: "assistant",
            content: "你好！我是 AgentOS相册 AGI ✨\n\n照片同步到你 Mac 本地后，我可以调用 Mac 本地 Apple Silicon 人物识别 + 场景识别引擎，帮你一键制作：\n• 2026 春节家庭团圆 PDF 相册\n• 1080p 微信直发回忆短视频 MP4\n• 朋友圈九宫格高清拼图\n• 离线互动网页相册",
            creation: nil
        )
    ]
    @Published var chatSending = false

    private var cancelSync = false
    private let ledgerKey = "agentos_ios_synced_ids_v1"

    init() {
        self.deviceLabel = UserDefaults.standard.string(forKey: "agentos_label") ?? "妈妈"
        self.serverUrl = UserDefaults.standard.string(forKey: "agentos_server_url") ?? "http://192.168.1.100:8793"
        self.token = UserDefaults.standard.string(forKey: "agentos_token") ?? "agentos-family-2026"
        self.syncedTotal = loadSyncedSet().count
    }

    var folderPreview: String {
        let lbl = deviceLabel.trimmingCharacters(in: .whitespacesAndNewlines)
        let safeLbl = (lbl.isEmpty ? "家人iPhone" : lbl).replacingOccurrences(of: " ", with: "_")
        let safeMdl = DeviceIdentity.modelName.replacingOccurrences(of: " ", with: "_")
        return "按手机归档/\(safeLbl)__\(safeMdl)/YYYY/YYYY-MM/"
    }

    func requestPhotoPermission() async {
        let st = await PHPhotoLibrary.requestAuthorization(for: .readWrite)
        photoAuthStatus = st
    }

    func discoverMac() async {
        statusMessage = "正在局域网自动搜索 Mac 电脑…"
        if await probeHealth(serverUrl) {
            await fetchMacStatus()
            return
        }
        if let found = await Task.detached(priority: .userInitiated, operation: { Self.udpDiscover() }).value {
            if await probeHealth(found) {
                serverUrl = found
                await fetchMacStatus()
                return
            }
        }
        macConnected = false
        statusMessage = "未搜到 Mac 电脑，请确认 iPhone 与 Mac 连在同一个 Wi-Fi"
    }

    private func probeHealth(_ base: String) async -> Bool {
        let clean = base.trimmingCharacters(in: .whitespacesAndNewlines).trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: clean + "/health") else { return false }
        var req = URLRequest(url: url, timeoutInterval: 2.5)
        req.httpMethod = "GET"
        do {
            let (data, resp) = try await URLSession.shared.data(for: req)
            if let http = resp as? HTTPURLResponse, (200..<300).contains(http.statusCode),
               let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
               obj["service"] as? String == "agentos-album-mac" {
                macConnected = true
                macHost = (obj["host"] as? String) ?? "Mac"
                statusMessage = "已连接 \(macHost)，随时可一键同步"
                return true
            }
        } catch {}
        return false
    }

    nonisolated private static func udpDiscover() -> String? {
        let fd = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP)
        guard fd >= 0 else { return nil }
        defer { close(fd) }

        var broadcast: Int32 = 1
        setsockopt(fd, SOL_SOCKET, SO_BROADCAST, &broadcast, socklen_t(MemoryLayout<Int32>.size))
        var tv = timeval(tv_sec: 2, tv_usec: 0)
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, socklen_t(MemoryLayout<timeval>.size))

        var addr = sockaddr_in()
        addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = CFSwapInt16HostToBig(48793)
        addr.sin_addr.s_addr = INADDR_BROADCAST

        let payload = Array("AGENTOS_ALBUM_DISCOVER".utf8)
        _ = payload.withUnsafeBytes { ptr in
            withUnsafePointer(to: &addr) { aPtr in
                aPtr.withMemoryRebound(to: sockaddr.self, capacity: 1) { sa in
                    sendto(fd, ptr.baseAddress, payload.count, 0, sa, socklen_t(MemoryLayout<sockaddr_in>.size))
                }
            }
        }

        var buf = [UInt8](repeating: 0, count: 1024)
        let n = recv(fd, &buf, buf.count, 0)
        guard n > 0 else { return nil }
        let data = Data(buf.prefix(Int(n)))
        if let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           obj["service"] as? String == "agentos-album-mac",
           let url = obj["url"] as? String {
            return url
        }
        return nil
    }

    func fetchMacStatus() async {
        guard let url = URL(string: cleanBase() + "/api/status") else { return }
        var req = URLRequest(url: url, timeoutInterval: 8)
        req.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        do {
            let (data, _) = try await URLSession.shared.data(for: req)
            struct Wrap: Codable { let ok: Bool; let stats: MacAlbumStats? }
            if let decoded = try? JSONDecoder().decode(Wrap.self, from: data), decoded.ok {
                macStats = decoded.stats
                macConnected = true
            }
        } catch {}
    }

    func stopSync() {
        cancelSync = true
    }

    func startFullPhotoSync() async {
        if photoAuthStatus != .authorized && photoAuthStatus != .limited {
            await requestPhotoPermission()
            guard photoAuthStatus == .authorized || photoAuthStatus == .limited else {
                statusMessage = "请先在系统弹窗中允许「访问所有照片」"
                return
            }
        }
        if syncing { return }
        syncing = true
        cancelSync = false
        defer { syncing = false }

        if !(await probeHealth(serverUrl)) {
            await discoverMac()
            guard macConnected else { return }
        }

        let opts = PHFetchOptions()
        opts.sortDescriptors = [NSSortDescriptor(key: "creationDate", ascending: false)]
        let fetch = PHAsset.fetchAssets(with: .image, options: opts)
        scannedTotal = fetch.count

        var syncedSet = loadSyncedSet()
        var todo: [PHAsset] = []
        fetch.enumerateObjects { asset, _, _ in
            if !syncedSet.contains(asset.localIdentifier) {
                todo.append(asset)
            }
        }
        pendingRemaining = todo.count
        syncedTotal = syncedSet.count

        if todo.isEmpty {
            statusMessage = "全部 \(scannedTotal) 张 iPhone 照片均已同步到 Mac！"
            await fetchMacStatus()
            return
        }

        var uploaded = 0
        for (idx, asset) in todo.enumerated() {
            if cancelSync {
                statusMessage = "已暂停，本轮已传 \(uploaded) 张（下次断点续传）"
                break
            }
            statusMessage = "正在 Wi-Fi 直传 Mac：\(idx + 1) / \(todo.count)…"
            if let (imgData, filename) = await loadOriginalImageData(asset: asset) {
                let takenMs = Int64((asset.creationDate?.timeIntervalSince1970 ?? Date().timeIntervalSince1970) * 1000.0)
                let ok = await uploadPhoto(data: imgData, filename: filename, takenMs: takenMs)
                if ok {
                    uploaded += 1
                    syncedSet.insert(asset.localIdentifier)
                    syncedTotal = syncedSet.count
                    pendingRemaining = max(0, todo.count - uploaded)
                    if uploaded % 10 == 0 { saveSyncedSet(syncedSet) }
                }
            }
        }
        saveSyncedSet(syncedSet)
        if !cancelSync {
            statusMessage = "同步完成！本轮新增 \(uploaded) 张，累计已同步 \(syncedTotal) 张"
        }
        await fetchMacStatus()
    }

    private func loadOriginalImageData(asset: PHAsset) async -> (Data, String)? {
        let resources = PHAssetResource.assetResources(for: asset)
        guard let res = resources.first(where: { $0.type == .photo }) ?? resources.first else { return nil }
        let fname = res.originalFilename
        return await withCheckedContinuation { cont in
            let data = NSMutableData()
            let opts = PHAssetResourceRequestOptions()
            opts.isNetworkAccessAllowed = true
            PHAssetResourceManager.default().requestData(for: res, options: opts, dataReceivedHandler: { chunk in
                data.append(chunk)
            }, completionHandler: { err in
                if err == nil && data.length > 1024 {
                    cont.resume(returning: (data as Data, fname))
                } else {
                    cont.resume(returning: nil)
                }
            })
        }
    }

    private func uploadPhoto(data: Data, filename: String, takenMs: Int64) async -> Bool {
        guard let url = URL(string: cleanBase() + "/api/photos/upload") else { return false }
        var req = URLRequest(url: url, timeoutInterval: 60)
        req.httpMethod = "POST"
        req.httpBody = data
        req.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        req.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
        req.setValue(urlEnc(filename), forHTTPHeaderField: "X-Photo-Name")
        req.setValue(urlEnc("iPhone/PhotoKit"), forHTTPHeaderField: "X-Photo-Relpath")
        req.setValue(String(takenMs), forHTTPHeaderField: "X-Photo-Taken-Ms")
        req.setValue(urlEnc(DeviceIdentity.deviceId), forHTTPHeaderField: "X-Device-Id")
        req.setValue(urlEnc(deviceLabel), forHTTPHeaderField: "X-Device-Label")
        req.setValue(urlEnc(DeviceIdentity.modelName), forHTTPHeaderField: "X-Device-Model")
        do {
            let (_, resp) = try await URLSession.shared.data(for: req)
            if let http = resp as? HTTPURLResponse { return (200..<300).contains(http.statusCode) }
        } catch {}
        return false
    }

    func sendAgiMessage(_ text: String) async {
        let msg = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !msg.isEmpty, !chatSending else { return }
        chatSending = true
        defer { chatSending = false }
        messages.append(ChatBubbleItem(role: "user", content: msg, creation: nil))

        guard let url = URL(string: cleanBase() + "/api/chat") else { return }
        var req = URLRequest(url: url, timeoutInterval: 180)
        req.httpMethod = "POST"
        req.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try? JSONSerialization.data(withJSONObject: ["message": msg])

        do {
            let (data, _) = try await URLSession.shared.data(for: req)
            struct Meta: Codable { let creation: AlbumCreation? }
            struct Resp: Codable { let ok: Bool; let reply: String?; let error: String?; let meta: Meta?; let stats: MacAlbumStats? }
            if let r = try? JSONDecoder().decode(Resp.self, from: data), r.ok {
                messages.append(ChatBubbleItem(role: "assistant", content: r.reply ?? "已完成", creation: r.meta?.creation))
                if let st = r.stats { macStats = st }
            } else {
                messages.append(ChatBubbleItem(role: "assistant", content: "制作失败，请确认 iPhone 与 Mac 连在同一 Wi-Fi", creation: nil))
            }
        } catch {
            messages.append(ChatBubbleItem(role: "assistant", content: "连接 Mac 超时：\(error.localizedDescription)", creation: nil))
        }
    }

    func creationDownloadURL(_ creation: AlbumCreation) -> URL? {
        let encodedTok = urlEnc(token)
        let sep = creation.downloadUrl.contains("?") ? "&" : "?"
        return URL(string: cleanBase() + creation.downloadUrl + sep + "token=" + encodedTok)
    }

    private func cleanBase() -> String {
        serverUrl.trimmingCharacters(in: .whitespacesAndNewlines).trimmingCharacters(in: CharacterSet(charactersIn: "/"))
    }

    private func urlEnc(_ s: String) -> String {
        s.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? s
    }

    private func loadSyncedSet() -> Set<String> {
        Set(UserDefaults.standard.stringArray(forKey: ledgerKey) ?? [])
    }

    private func saveSyncedSet(_ set: Set<String>) {
        UserDefaults.standard.set(Array(set), forKey: ledgerKey)
    }
}
