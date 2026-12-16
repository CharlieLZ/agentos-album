import Foundation
import Vision
import AppKit
import CoreGraphics

struct FaceOut: Codable {
    let x: Double
    let y: Double
    let w: Double
    let h: Double
    let quality: Double
    let featureB64: String
}

struct TagOut: Codable {
    let label: String
    let confidence: Double
}

struct VisionResult: Codable {
    let ok: Bool
    let width: Int
    let height: Int
    let faces: [FaceOut]
    let tags: [TagOut]
    let ocrText: String
    let imageFeatureB64: String
    let error: String?
}

func featurePrintBase64(for cgImage: CGImage) -> String {
    let req = VNGenerateImageFeaturePrintRequest()
    let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
    do {
        try handler.perform([req])
        if let obs = req.results?.first as? VNFeaturePrintObservation {
            // Raw float32 vector data (typically 2048 floats = 8192 bytes on macOS Vision)
            return obs.data.base64EncodedString()
        }
    } catch {
        return ""
    }
    return ""
}

func outputJson(_ res: VisionResult) {
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.withoutEscapingSlashes]
    if let data = try? encoder.encode(res), let s = String(data: data, encoding: .utf8) {
        print(s)
    } else {
        print("{\"ok\":false,\"width\":0,\"height\":0,\"faces\":[],\"tags\":[],\"ocrText\":\"\",\"imageFeatureB64\":\"\",\"error\":\"encode_failed\"}")
    }
}

guard CommandLine.arguments.count >= 2 else {
    outputJson(VisionResult(ok: false, width: 0, height: 0, faces: [], tags: [], ocrText: "", imageFeatureB64: "", error: "missing_path"))
    exit(1)
}

let path = CommandLine.arguments[1]
let url = URL(fileURLWithPath: path)

guard let nsImg = NSImage(contentsOf: url),
      var rect = Optional(CGRect(origin: .zero, size: nsImg.size)),
      let cgImage = nsImg.cgImage(forProposedRect: &rect, context: nil, hints: nil) else {
    outputJson(VisionResult(ok: false, width: 0, height: 0, faces: [], tags: [], ocrText: "", imageFeatureB64: "", error: "load_image_failed"))
    exit(2)
}

let imgW = cgImage.width
let imgH = cgImage.height

let faceReq = VNDetectFaceCaptureQualityRequest()
let classifyReq = VNClassifyImageRequest()
let textReq = VNRecognizeTextRequest()
textReq.recognitionLevel = .fast
textReq.usesLanguageCorrection = true
textReq.recognitionLanguages = ["zh-Hans", "en-US"]
let imgFeatReq = VNGenerateImageFeaturePrintRequest()

let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
do {
    try handler.perform([faceReq, classifyReq, textReq, imgFeatReq])
} catch {
    outputJson(VisionResult(ok: false, width: imgW, height: imgH, faces: [], tags: [], ocrText: "", imageFeatureB64: "", error: error.localizedDescription))
    exit(3)
}

var facesOut: [FaceOut] = []
if let faceResults = faceReq.results {
    for obs in faceResults {
        let bb = obs.boundingBox
        // Vision boundingBox origin is bottom-left; convert to top-left normalized coords
        let nx = max(0.0, min(1.0, Double(bb.origin.x)))
        let ny = max(0.0, min(1.0, Double(1.0 - bb.origin.y - bb.size.height)))
        let nw = max(0.0, min(1.0 - nx, Double(bb.size.width)))
        let nh = max(0.0, min(1.0 - ny, Double(bb.size.height)))
        let quality = Double(obs.faceCaptureQuality ?? 0.5)

        // Crop face with slight margin for stable feature print embedding
        let padX = nw * 0.18
        let padY = nh * 0.22
        let cx = max(0.0, nx - padX) * Double(imgW)
        let cy = max(0.0, ny - padY) * Double(imgH)
        let cw = min(Double(imgW) - cx, (nw + padX * 2.0) * Double(imgW))
        let ch = min(Double(imgH) - cy, (nh + padY * 2.0) * Double(imgH))

        var fB64 = ""
        if cw >= 24 && ch >= 24 {
            let cropRect = CGRect(x: cx, y: cy, width: cw, height: ch)
            if let cropped = cgImage.cropping(to: cropRect) {
                fB64 = featurePrintBase64(for: cropped)
            }
        }
        facesOut.append(FaceOut(
            x: (nx * 10000).rounded() / 10000,
            y: (ny * 10000).rounded() / 10000,
            w: (nw * 10000).rounded() / 10000,
            h: (nh * 10000).rounded() / 10000,
            quality: (quality * 1000).rounded() / 1000,
            featureB64: fB64
        ))
    }
}

var tagsOut: [TagOut] = []
if let classResults = classifyReq.results {
    for obs in classResults where obs.confidence >= 0.18 {
        tagsOut.append(TagOut(
            label: obs.identifier,
            confidence: (Double(obs.confidence) * 1000).rounded() / 1000
        ))
        if tagsOut.count >= 12 { break }
    }
}

var ocrLines: [String] = []
if let textResults = textReq.results {
    for obs in textResults {
        if let top = obs.topCandidates(1).first {
            let s = top.string.trimmingCharacters(in: .whitespacesAndNewlines)
            if !s.isEmpty {
                ocrLines.append(s)
            }
        }
    }
}

var imgFeatB64 = ""
if let obs = imgFeatReq.results?.first as? VNFeaturePrintObservation {
    imgFeatB64 = obs.data.base64EncodedString()
}

let joinedOcr = String(ocrLines.joined(separator: " ").prefix(600))
outputJson(VisionResult(
    ok: true,
    width: imgW,
    height: imgH,
    faces: facesOut,
    tags: tagsOut,
    ocrText: joinedOcr,
    imageFeatureB64: imgFeatB64,
    error: nil
))
