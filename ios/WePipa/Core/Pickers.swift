import SwiftUI
import PhotosUI
import QuickLook
import UniformTypeIdentifiers
import AVFoundation
import Photos

/// Copia los archivos elegidos a almacenamiento propio: las URL con alcance de seguridad caducan y las sesiones en segundo plano necesitan archivos locales.
enum FileStaging {
    static var tempRoot: URL { AppGroup.directory("Picked") }

    static func newFolder() -> URL {
        let d = tempRoot.appendingPathComponent(UUID().uuidString, isDirectory: true)
        try? FileManager.default.createDirectory(at: d, withIntermediateDirectories: true)
        return d
    }

    static func hasSpace(for bytes: Int64) -> Bool {
        let values = try? tempRoot.resourceValues(forKeys: [.volumeAvailableCapacityForImportantUsageKey])
        guard let free = values?.volumeAvailableCapacityForImportantUsage else { return true }
        return free > bytes + 200 * 1024 * 1024
    }

    /// Importa URL del selector de Archivos (archivos o carpetas, conservando la estructura).
    static func importURLs(_ urls: [URL]) async throws -> [PickedFile] {
        try await Task.detached(priority: .userInitiated) {
            var out: [PickedFile] = []
            let fm = FileManager.default
            for url in urls {
                let scoped = url.startAccessingSecurityScopedResource()
                defer { if scoped { url.stopAccessingSecurityScopedResource() } }
                var isDir: ObjCBool = false
                guard fm.fileExists(atPath: url.path, isDirectory: &isDir) else { continue }
                if isDir.boolValue {
                    let base = url.lastPathComponent
                    guard let en = fm.enumerator(at: url, includingPropertiesForKeys: [.isRegularFileKey], options: [.skipsHiddenFiles]) else { continue }
                    for case let f as URL in en where (try? f.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile) == true {
                        let rel = base + "/" + f.path.replacingOccurrences(of: url.path + "/", with: "")
                        out.append(try copy(f, relativePath: rel))
                    }
                } else {
                    out.append(try copy(url, relativePath: url.lastPathComponent))
                }
            }
            return out
        }.value
    }

    nonisolated static func copy(_ src: URL, relativePath: String) throws -> PickedFile {
        let folder = AppGroup.directory("Picked").appendingPathComponent(UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let dest = folder.appendingPathComponent(src.lastPathComponent)
        try FileManager.default.copyItem(at: src, to: dest)
        let size = (try FileManager.default.attributesOfItem(atPath: dest.path)[.size] as? NSNumber)?.int64Value ?? 0
        let mime = UTType(filenameExtension: dest.pathExtension)?.preferredMIMEType
        return PickedFile(url: dest, name: dest.lastPathComponent, relativePath: relativePath, size: size, mime: mime)
    }
}

/// Foto/video del selector nativo (no requiere permiso de acceso a toda la galería).
struct PickedMedia: Transferable {
    let url: URL
    static var transferRepresentation: some TransferRepresentation {
        FileRepresentation(importedContentType: .item) { received in
            let folder = AppGroup.directory("Picked").appendingPathComponent(UUID().uuidString, isDirectory: true)
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            let dest = folder.appendingPathComponent(received.file.lastPathComponent)
            try FileManager.default.copyItem(at: received.file, to: dest)
            return PickedMedia(url: dest)
        }
    }
    func asPickedFile() throws -> PickedFile {
        let size = (try FileManager.default.attributesOfItem(atPath: url.path)[.size] as? NSNumber)?.int64Value ?? 0
        return PickedFile(url: url, name: url.lastPathComponent, relativePath: url.lastPathComponent, size: size,
                          mime: UTType(filenameExtension: url.pathExtension)?.preferredMIMEType)
    }
}

#if os(iOS)
/// Cámara (foto o video). Requiere NSCameraUsageDescription.
struct CameraPicker: UIViewControllerRepresentable {
    var onPick: (PickedFile) -> Void
    @Environment(\.dismiss) private var dismiss

    init(onPick: @escaping (PickedFile) -> Void) { self.onPick = onPick }

    static var isAvailable: Bool { UIImagePickerController.isSourceTypeAvailable(.camera) }

    func makeUIViewController(context: Context) -> UIImagePickerController {
        let p = UIImagePickerController()
        p.sourceType = .camera
        p.mediaTypes = [UTType.image.identifier, UTType.movie.identifier]
        p.delegate = context.coordinator
        return p
    }
    func updateUIViewController(_ uiViewController: UIImagePickerController, context: Context) {}
    func makeCoordinator() -> Coordinator { Coordinator(self) }

    final class Coordinator: NSObject, UIImagePickerControllerDelegate, UINavigationControllerDelegate {
        let parent: CameraPicker
        init(_ p: CameraPicker) { parent = p }
        func imagePickerController(_ picker: UIImagePickerController, didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey: Any]) {
            defer { parent.dismiss() }
            let folder = FileStaging.newFolder()
            let stamp = Int(Date().timeIntervalSince1970)
            do {
                if let movie = info[.mediaURL] as? URL {
                    let dest = folder.appendingPathComponent("VID_\(stamp).\(movie.pathExtension.isEmpty ? "mov" : movie.pathExtension)")
                    try FileManager.default.copyItem(at: movie, to: dest)
                    parent.onPick(try MediaFile.make(dest))
                } else if let img = info[.originalImage] as? UIImage, let data = img.jpegData(compressionQuality: 0.92) {
                    let dest = folder.appendingPathComponent("IMG_\(stamp).jpg")
                    try data.write(to: dest)
                    parent.onPick(try MediaFile.make(dest))
                }
            } catch { /* se ignora: el usuario puede repetir la captura */ }
        }
        func imagePickerControllerDidCancel(_ picker: UIImagePickerController) { parent.dismiss() }
    }
}

#endif

enum MediaFile {
    static func make(_ url: URL) throws -> PickedFile {
        let size = (try FileManager.default.attributesOfItem(atPath: url.path)[.size] as? NSNumber)?.int64Value ?? 0
        return PickedFile(url: url, name: url.lastPathComponent, relativePath: url.lastPathComponent, size: size,
                          mime: UTType(filenameExtension: url.pathExtension)?.preferredMIMEType)
    }
}

#if os(iOS)
/// Vista previa con Quick Look.
struct QuickLookView: UIViewControllerRepresentable {
    let urls: [URL]
    var index = 0
    func makeUIViewController(context: Context) -> UINavigationController {
        let ql = QLPreviewController()
        ql.dataSource = context.coordinator
        ql.currentPreviewItemIndex = index
        return UINavigationController(rootViewController: ql)
    }
    func updateUIViewController(_ uiViewController: UINavigationController, context: Context) {}
    func makeCoordinator() -> Coordinator { Coordinator(urls) }
    final class Coordinator: NSObject, QLPreviewControllerDataSource {
        let urls: [URL]
        init(_ u: [URL]) { urls = u }
        func numberOfPreviewItems(in controller: QLPreviewController) -> Int { urls.count }
        func previewController(_ controller: QLPreviewController, previewItemAt index: Int) -> QLPreviewItem { urls[index] as NSURL }
    }
}

struct ShareSheet: UIViewControllerRepresentable {
    let items: [Any]
    func makeUIViewController(context: Context) -> UIActivityViewController { UIActivityViewController(activityItems: items, applicationActivities: nil) }
    func updateUIViewController(_ uiViewController: UIActivityViewController, context: Context) {}
}

/// Exportar a la app Archivos (iCloud Drive u otros proveedores).
struct DocumentExporter: UIViewControllerRepresentable {
    let urls: [URL]
    func makeUIViewController(context: Context) -> UIDocumentPickerViewController { UIDocumentPickerViewController(forExporting: urls, asCopy: true) }
    func updateUIViewController(_ uiViewController: UIDocumentPickerViewController, context: Context) {}
}
#else
/// En Mac, «exportar» = elegir una carpeta y copiar ahí los archivos (sin sobrescribir los existentes).
enum FolderExporter {
    @MainActor static func export(_ urls: [URL]) {
        let panel = NSOpenPanel()
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.canCreateDirectories = true
        panel.prompt = tr("dl.export")
        guard panel.runModal() == .OK, let folder = panel.url else { return }
        let scoped = folder.startAccessingSecurityScopedResource()
        defer { if scoped { folder.stopAccessingSecurityScopedResource() } }
        let fm = FileManager.default
        var failures: [String] = []
        for src in urls {
            let base = src.deletingPathExtension().lastPathComponent, ext = src.pathExtension
            var dest = folder.appendingPathComponent(src.lastPathComponent)
            var n = 2
            while fm.fileExists(atPath: dest.path) {
                dest = folder.appendingPathComponent(ext.isEmpty ? "\(base) \(n)" : "\(base) \(n).\(ext)")
                n += 1
            }
            do {
                try fm.copyItem(at: src, to: dest)
            } catch {
                failures.append("\(src.lastPathComponent): \(error.localizedDescription)")
            }
        }
        if !failures.isEmpty {
            let alert = NSAlert()
            alert.alertStyle = .warning
            alert.messageText = tr("dl.export_failed")
            alert.informativeText = failures.joined(separator: "\n\n")
            alert.runModal()
        }
    }
}
#endif

extension View {
    /// Vista previa Quick Look: hoja con `QLPreviewController` en iOS, panel nativo de Quick Look en macOS.
    func quickLook(isPresented: Binding<Bool>, urls: [URL]) -> some View {
        #if os(iOS)
        sheet(isPresented: isPresented) { QuickLookView(urls: urls) }
        #else
        quickLookPreview(Binding(get: { isPresented.wrappedValue ? urls.first : nil },
                                 set: { if $0 == nil { isPresented.wrappedValue = false } }), in: urls)
        #endif
    }

    /// Acciones sobre archivos descargados (vista previa, exportar, compartir) con la presentación propia de cada plataforma.
    /// En macOS compartir se hace con `ShareLink` directamente en la fila, por lo que `sharing` no se usa.
    func fileActions(preview: Binding<[URL]?>, exporting: Binding<[URL]?>, sharing: Binding<[Any]?>) -> some View {
        let previewing = Binding(get: { preview.wrappedValue != nil }, set: { if !$0 { preview.wrappedValue = nil } })
        #if os(iOS)
        return quickLook(isPresented: previewing, urls: preview.wrappedValue ?? [])
            .sheet(isPresented: Binding(get: { exporting.wrappedValue != nil }, set: { if !$0 { exporting.wrappedValue = nil } })) {
                DocumentExporter(urls: exporting.wrappedValue ?? [])
            }
            .sheet(isPresented: Binding(get: { sharing.wrappedValue != nil }, set: { if !$0 { sharing.wrappedValue = nil } })) {
                ShareSheet(items: sharing.wrappedValue ?? [])
            }
        #else
        return quickLook(isPresented: previewing, urls: preview.wrappedValue ?? [])
            .onChange(of: exporting.wrappedValue) { _, urls in
                guard let urls else { return }
                exporting.wrappedValue = nil
                Task { FolderExporter.export(urls) }   // panel modal fuera del ciclo de actualización de la vista
            }
        #endif
    }
}

enum PhotoSaver {
    static func canSave(_ url: URL) -> Bool {
        guard let t = UTType(filenameExtension: url.pathExtension) else { return false }
        return t.conforms(to: .image) || t.conforms(to: .movie)
    }
    /// Pide solo permiso de "añadir" (no lectura de la galería).
    static func save(_ url: URL) async -> Bool {
        let status = await PHPhotoLibrary.requestAuthorization(for: .addOnly)
        guard status == .authorized || status == .limited else { return false }
        let isVideo = UTType(filenameExtension: url.pathExtension)?.conforms(to: .movie) ?? false
        return await withCheckedContinuation { cont in
            PHPhotoLibrary.shared().performChanges({
                let req = PHAssetCreationRequest.forAsset()
                req.addResource(with: isVideo ? .video : .photo, fileURL: url, options: nil)
            }) { ok, _ in cont.resume(returning: ok) }
        }
    }
}

#if os(iOS)
/// Lector de QR para configurar el servidor.
struct QRScannerView: UIViewControllerRepresentable {
    var onCode: (String) -> Void
    func makeUIViewController(context: Context) -> ScannerController { let c = ScannerController(); c.onCode = onCode; return c }
    func updateUIViewController(_ uiViewController: ScannerController, context: Context) {}

    final class ScannerController: UIViewController, AVCaptureMetadataOutputObjectsDelegate {
        var onCode: ((String) -> Void)?
        private let session = AVCaptureSession()
        private var done = false

        override func viewDidLoad() {
            super.viewDidLoad()
            view.backgroundColor = .black
            guard let device = AVCaptureDevice.default(for: .video), let input = try? AVCaptureDeviceInput(device: device), session.canAddInput(input) else { return }
            session.addInput(input)
            let output = AVCaptureMetadataOutput()
            guard session.canAddOutput(output) else { return }
            session.addOutput(output)
            output.setMetadataObjectsDelegate(self, queue: .main)
            output.metadataObjectTypes = [.qr]
            let layer = AVCaptureVideoPreviewLayer(session: session)
            layer.videoGravity = .resizeAspectFill
            layer.frame = view.bounds
            view.layer.addSublayer(layer)
            DispatchQueue.global(qos: .userInitiated).async { [session] in session.startRunning() }
        }
        override func viewDidLayoutSubviews() {
            super.viewDidLayoutSubviews()
            view.layer.sublayers?.first { $0 is AVCaptureVideoPreviewLayer }?.frame = view.bounds
        }
        override func viewWillDisappear(_ animated: Bool) {
            super.viewWillDisappear(animated)
            if session.isRunning { session.stopRunning() }
        }
        func metadataOutput(_ output: AVCaptureMetadataOutput, didOutput metadataObjects: [AVMetadataObject], from connection: AVCaptureConnection) {
            guard !done, let code = (metadataObjects.first as? AVMetadataMachineReadableCodeObject)?.stringValue else { return }
            done = true
            Haptics.success()
            onCode?(code)
        }
    }
}
#endif
