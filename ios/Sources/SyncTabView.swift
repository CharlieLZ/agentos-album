import SwiftUI

struct SyncTabView: View {
    @ObservedObject var mgr: PhotoSyncManager
    private let presetLabels = ["妈妈", "爸爸", "爷爷", "奶奶", "老婆", "Charlie", "姐姐", "哥哥"]

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 14) {
                    // 1. Device Label Card
                    VStack(alignment: .leading, spacing: 10) {
                        HStack {
                            Text("1. 给这部 iPhone 打标签").font(.headline)
                            Spacer()
                            Text(DeviceIdentity.modelName).font(.caption).foregroundColor(.secondary)
                        }
                        LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 8), count: 4), spacing: 8) {
                            ForEach(presetLabels, id: \.self) { lbl in
                                Button(lbl) { mgr.deviceLabel = lbl }
                                    .font(.subheadline.weight(.semibold))
                                    .frame(maxWidth: .infinity)
                                    .padding(.vertical, 8)
                                    .background(mgr.deviceLabel == lbl ? Color(red: 0.78, green: 0.24, blue: 0.22) : Color(.systemGray6))
                                    .foregroundColor(mgr.deviceLabel == lbl ? .white : .primary)
                                    .clipShape(Capsule())
                            }
                        }
                        TextField("自定义手机标签（如：妈妈的iPhone）", text: $mgr.deviceLabel)
                            .textFieldStyle(.roundedBorder)
                        Text("电脑归档目录：\(mgr.folderPreview)")
                            .font(.caption.monospaced())
                            .padding(8)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(Color(.systemGray6))
                            .cornerRadius(10)
                    }
                    .padding()
                    .background(Color.white)
                    .cornerRadius(18)

                    // 2. Sync Action Card
                    VStack(alignment: .leading, spacing: 12) {
                        HStack {
                            Text("2. 同步全部照片到 Mac").font(.headline)
                            Spacer()
                            Button(mgr.macConnected ? "已连 Mac" : "搜索电脑") {
                                Task { await mgr.discoverMac() }
                            }
                            .font(.caption.weight(.bold))
                            .padding(.horizontal, 10).padding(.vertical, 5)
                            .background(mgr.macConnected ? Color.green.opacity(0.15) : Color.orange.opacity(0.15))
                            .foregroundColor(mgr.macConnected ? .green : .orange)
                            .clipShape(Capsule())
                        }

                        HStack(spacing: 10) {
                            metricBox(title: "手机总照片", val: mgr.scannedTotal > 0 ? "\(mgr.scannedTotal)" : "-")
                            metricBox(title: "已同步电脑", val: "\(mgr.syncedTotal)")
                            metricBox(title: "待同步", val: "\(mgr.pendingRemaining)")
                        }

                        Text(mgr.statusMessage).font(.footnote).foregroundColor(.secondary)

                        Button {
                            if mgr.syncing { mgr.stopSync() }
                            else { Task { await mgr.startFullPhotoSync() } }
                        } label: {
                            Text(mgr.syncing ? "暂停同步" : "一键同步全部 iPhone 照片")
                                .font(.headline)
                                .frame(maxWidth: .infinity)
                                .padding(.vertical, 14)
                                .background(Color(red: 0.78, green: 0.24, blue: 0.22))
                                .foregroundColor(.white)
                                .cornerRadius(14)
                        }
                    }
                    .padding()
                    .background(Color.white)
                    .cornerRadius(18)

                    // 3. Mac Archive Status
                    if let stats = mgr.macStats {
                        VStack(alignment: .leading, spacing: 8) {
                            Text("3. 电脑家庭相册库（共 \(stats.totalPhotos) 张 · \(String(format: "%.1f", stats.totalMb)) MB）")
                                .font(.headline)
                            Text(stats.archiveRoot).font(.caption).foregroundColor(.secondary)
                            ForEach(stats.devices) { d in
                                HStack {
                                    VStack(alignment: .leading, spacing: 2) {
                                        Text("\(d.deviceLabel) (\(d.deviceModel))").font(.subheadline.weight(.semibold))
                                        Text(d.folderName).font(.caption2).foregroundColor(.secondary)
                                    }
                                    Spacer()
                                    Text("\(d.photoCount) 张").font(.subheadline.bold())
                                }
                                .padding(10)
                                .background(Color(.systemGray6))
                                .cornerRadius(12)
                            }
                        }
                        .padding()
                        .background(Color.white)
                        .cornerRadius(18)
                    }
                }
                .padding()
            }
            .background(Color(red: 0.97, green: 0.97, blue: 0.96))
            .navigationTitle("AgentOS相册")
            .task { await mgr.discoverMac() }
        }
    }

    private func metricBox(title: String, val: String) -> some View {
        VStack(spacing: 4) {
            Text(val).font(.title3.bold())
            Text(title).font(.caption2).foregroundColor(.secondary)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 10)
        .background(Color(.systemGray6))
        .cornerRadius(12)
    }
}
