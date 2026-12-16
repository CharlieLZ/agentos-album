import SwiftUI

@main
struct AgentOSAlbumApp: App {
    @StateObject private var syncManager = PhotoSyncManager()

    var body: some Scene {
        WindowGroup {
            TabView {
                SyncTabView(mgr: syncManager)
                    .tabItem {
                        Label("相册同步", systemImage: "photo.on.rectangle.angled")
                    }
                AgiAlbumTabView(mgr: syncManager)
                    .tabItem {
                        Label("制作相册", systemImage: "sparkles")
                    }
            }
            .tint(Color(red: 0.78, green: 0.24, blue: 0.22))
        }
    }
}
