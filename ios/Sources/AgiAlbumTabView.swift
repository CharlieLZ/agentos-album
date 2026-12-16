import SwiftUI

struct AgiAlbumTabView: View {
    @ObservedObject var mgr: PhotoSyncManager
    @State private var inputText = ""
    @Environment(\.openURL) private var openURL

    private let quickPrompts = [
        "帮我做一个2026春节家庭团圆PDF相册",
        "把精选照片做成家庭回忆短视频",
        "精选最清晰的9张做朋友圈九宫格拼图",
        "识别所有照片里的人物和场景",
        "做一个互动网页相册"
    ]

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                ScrollViewReader { proxy in
                    ScrollView {
                        LazyVStack(alignment: .leading, spacing: 12) {
                            ForEach(mgr.messages) { msg in
                                VStack(alignment: msg.role == "user" ? .trailing : .leading, spacing: 8) {
                                    Text(msg.content)
                                        .font(.subheadline)
                                        .padding(12)
                                        .background(msg.role == "user" ? Color(red: 0.78, green: 0.24, blue: 0.22) : Color.white)
                                        .foregroundColor(msg.role == "user" ? .white : .primary)
                                        .cornerRadius(16)

                                    if let c = msg.creation, let dl = mgr.creationDownloadURL(c) {
                                        VStack(alignment: .leading, spacing: 6) {
                                            Text("✨ \(c.title)（\(String(format: "%.2f", c.sizeMb)) MB）")
                                                .font(.subheadline.bold())
                                            Text(c.summary).font(.caption).foregroundColor(.secondary)
                                            Button("预览 / 下载保存到 iPhone") { openURL(dl) }
                                                .font(.subheadline.bold())
                                                .frame(maxWidth: .infinity)
                                                .padding(.vertical, 9)
                                                .background(Color(red: 0.78, green: 0.24, blue: 0.22))
                                                .foregroundColor(.white)
                                                .cornerRadius(10)
                                        }
                                        .padding(12)
                                        .background(Color(red: 0.99, green: 0.95, blue: 0.94))
                                        .cornerRadius(14)
                                    }
                                }
                                .frame(maxWidth: .infinity, alignment: msg.role == "user" ? .trailing : .leading)
                                .id(msg.id)
                            }
                        }
                        .padding()
                    }
                    .onChange(of: mgr.messages.count) { _ in
                        if let last = mgr.messages.last { proxy.scrollTo(last.id, anchor: .bottom) }
                    }
                }

                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 8) {
                        ForEach(quickPrompts, id: \.self) { q in
                            Button(q) {
                                Task { await mgr.sendAgiMessage(q) }
                            }
                            .font(.caption.weight(.semibold))
                            .padding(.horizontal, 12).padding(.vertical, 7)
                            .background(Color.white)
                            .cornerRadius(999)
                        }
                    }
                    .padding(.horizontal, 12).padding(.vertical, 6)
                }

                HStack(spacing: 8) {
                    TextField("告诉 AGI 你想做什么相册…", text: $inputText)
                        .textFieldStyle(.roundedBorder)
                    Button(mgr.chatSending ? "制作中" : "发送") {
                        let txt = inputText
                        inputText = ""
                        Task { await mgr.sendAgiMessage(txt) }
                    }
                    .disabled(mgr.chatSending)
                    .font(.subheadline.bold())
                    .padding(.horizontal, 14).padding(.vertical, 8)
                    .background(Color(red: 0.78, green: 0.24, blue: 0.22))
                    .foregroundColor(.white)
                    .clipShape(Capsule())
                }
                .padding(10)
                .background(Color.white)
            }
            .background(Color(red: 0.97, green: 0.97, blue: 0.96))
            .navigationTitle("制作相册 · AGI")
        }
    }
}
