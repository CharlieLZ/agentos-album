import Foundation
import UIKit

enum DeviceIdentity {
    static var deviceId: String {
        if let saved = UserDefaults.standard.string(forKey: "agentos_ios_dev_id"), !saved.isEmpty {
            return saved
        }
        let fresh = (UIDevice.current.identifierForVendor?.uuidString ?? UUID().uuidString)
            .replacingOccurrences(of: "-", with: "")
            .prefix(16)
        let id = "ios_" + String(fresh)
        UserDefaults.standard.set(id, forKey: "agentos_ios_dev_id")
        return id
    }

    static var modelName: String {
        var sys = utsname()
        uname(&sys)
        let raw = withUnsafePointer(to: &sys.machine) {
            $0.withMemoryRebound(to: CChar.self, capacity: 1) { String(validatingUTF8: $0) ?? "iPhone" }
        }
        let map: [String: String] = [
            "iPhone14,2": "iPhone 13 Pro", "iPhone14,3": "iPhone 13 Pro Max",
            "iPhone14,5": "iPhone 13", "iPhone14,7": "iPhone 14",
            "iPhone14,8": "iPhone 14 Plus", "iPhone15,2": "iPhone 14 Pro",
            "iPhone15,3": "iPhone 14 Pro Max", "iPhone15,4": "iPhone 15",
            "iPhone15,5": "iPhone 15 Plus", "iPhone16,1": "iPhone 15 Pro",
            "iPhone16,2": "iPhone 15 Pro Max", "iPhone17,1": "iPhone 16 Pro",
            "iPhone17,2": "iPhone 16 Pro Max", "iPhone17,3": "iPhone 16",
            "iPhone17,4": "iPhone 16 Plus"
        ]
        return map[raw] ?? raw
    }
}

struct MacDeviceInfo: Codable, Identifiable {
    var id: String { deviceId }
    let deviceId: String
    let deviceLabel: String
    let deviceModel: String
    let folderName: String
    let photoCount: Int
    let lastSeenAt: String
}

struct PersonCluster: Codable, Identifiable {
    var id: Int { personId }
    let personId: Int
    let name: String
    let avatarUrl: String
    let faceCount: Int
}

struct AlbumCreation: Codable, Identifiable {
    let id: String
    let kind: String
    let title: String
    let style: String
    let filename: String
    let relFile: String
    let downloadUrl: String
    let photoCount: Int
    let sizeMb: Double
    let summary: String
    let createdAt: String
}

struct MacAlbumStats: Codable {
    let archiveRoot: String
    let totalPhotos: Int
    let analyzedPhotos: Int
    let totalMb: Double
    let devices: [MacDeviceInfo]
    let people: [PersonCluster]
    let creations: [AlbumCreation]
}

struct ChatBubbleItem: Identifiable {
    let id = UUID()
    let role: String
    let content: String
    let creation: AlbumCreation?
}
