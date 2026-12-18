import Foundation
import Vision
import AppKit
import CoreImage

struct InputItem: Codable {
    let sha: String
    let fullPath: String
    let autoRotate: Int?
}

struct PhotoCurateResult: Codable {
    let sha: String
    let ok: Bool
    let faceCaptureQualities: [Float]
    let maxFaceQuality: Float
    let avgFaceQuality: Float
    let topScenes: [String]
    let isDocumentOrScreen: Bool
    let ocrCharCount: Int
    let featurePrintB64: String
}

func loadOrientedCGImage(path: String, autoRotateCW: Int) -> CGImage? {
    guard let src = CGImageSourceCreateWithURL(URL(fileURLWithPath: path) as CFURL, nil) else { return nil }
    let opts: [CFString: Any] = [
        kCGImageSourceCreateThumbnailFromImageAlways: true,
        kCGImageSourceThumbnailMaxPixelSize: 1024,
        kCGImageSourceCreateThumbnailWithTransform: true
    ]
    guard let cg = CGImageSourceCreateThumbnailAtIndex(src, 0, opts as CFDictionary) else { return nil }
    if autoRotateCW == 0 { return cg }
    var ci = CIImage(cgImage: cg)
    let orient: CGImagePropertyOrientation
    switch autoRotateCW {
    case 90: orient = .right
    case 180: orient = .down
    case 270: orient = .left
    default: orient = .up
    }
    ci = ci.oriented(orient)
    let ctx = CIContext(options: nil)
    return ctx.createCGImage(ci, from: ci.extent)
}

let args = CommandLine.arguments
if args.count < 3 {
    fputs("Usage: vision_curator <input_manifest.json> <output_vision.json>\n", stderr)
    exit(1)
}

let inData = try Data(contentsOf: URL(fileURLWithPath: args[1]))
let items = try JSONDecoder().decode([InputItem].self, from: inData)
var results: [PhotoCurateResult] = []
let start = Date()

for (idx, item) in items.enumerated() {
    autoreleasepool {
        guard let cg = loadOrientedCGImage(path: item.fullPath, autoRotateCW: item.autoRotate ?? 0) else {
            results.append(PhotoCurateResult(
                sha: item.sha, ok: false, faceCaptureQualities: [],
                maxFaceQuality: 0, avgFaceQuality: 0, topScenes: [],
                isDocumentOrScreen: false, ocrCharCount: 0, featurePrintB64: ""
            ))
            return
        }

        let fpReq = VNGenerateImageFeaturePrintRequest()
        let fqReq = VNDetectFaceCaptureQualityRequest()
        let clsReq = VNClassifyImageRequest()
        let ocrReq = VNRecognizeTextRequest()
        ocrReq.recognitionLevel = .fast
        ocrReq.recognitionLanguages = ["zh-Hans", "en-US"]

        let handler = VNImageRequestHandler(cgImage: cg, options: [:])
        do {
            try handler.perform([fpReq, fqReq, clsReq, ocrReq])
        } catch {
            results.append(PhotoCurateResult(
                sha: item.sha, ok: false, faceCaptureQualities: [],
                maxFaceQuality: 0, avgFaceQuality: 0, topScenes: [],
                isDocumentOrScreen: false, ocrCharCount: 0, featurePrintB64: ""
            ))
            return
        }

        var fpB64 = ""
        if let obs = fpReq.results?.first as? VNFeaturePrintObservation {
            fpB64 = obs.data.base64EncodedString()
        }

        let fqs: [Float] = (fqReq.results ?? []).compactMap { $0.faceCaptureQuality }
        let maxFQ = fqs.max() ?? 0
        let avgFQ = fqs.isEmpty ? 0 : (fqs.reduce(0, +) / Float(fqs.count))

        let cls = (clsReq.results ?? []).filter { $0.confidence >= 0.18 }.prefix(6)
        let scenes = cls.map { $0.identifier }
        let docKeywords = [
            "document", "text", "screenshot", "receipt", "paper", "card",
            "diagram", "webpage", "sign", "poster", "menu", "book", "newspaper"
        ]
        let isDocScene = cls.contains { c in
            c.confidence >= 0.35 && docKeywords.contains { c.identifier.lowercased().contains($0) }
        }

        let ocrText = (ocrReq.results ?? []).compactMap { $0.topCandidates(1).first?.string }.joined(separator: " ")
        let ocrCount = ocrText.count
        let isDoc = isDocScene || ocrCount >= 32

        results.append(PhotoCurateResult(
            sha: item.sha,
            ok: true,
            faceCaptureQualities: fqs,
            maxFaceQuality: maxFQ,
            avgFaceQuality: avgFQ,
            topScenes: scenes,
            isDocumentOrScreen: isDoc,
            ocrCharCount: ocrCount,
            featurePrintB64: fpB64
        ))

        if (idx + 1) % 80 == 0 || idx + 1 == items.count {
            let elapsed = Date().timeIntervalSince(start)
            fputs(
                String(format: "  [vision_curator %d/%d] %.1fs (%.1f img/s)\n", idx + 1, items.count, elapsed, Double(idx + 1) / max(0.1, elapsed)),
                stderr
            )
        }
    }
}

let outData = try JSONEncoder().encode(results)
try outData.write(to: URL(fileURLWithPath: args[2]))
fputs("[vision_curator] Done.\n", stderr)
