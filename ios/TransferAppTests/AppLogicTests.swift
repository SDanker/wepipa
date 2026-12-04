#if os(iOS)
import XCTest
@testable import TransferApp

/// Pruebas que requieren iOS (UIKit/Observation/SwiftUI). No se pueden ejecutar fuera de Xcode.
@MainActor
final class AppLogicTests: XCTestCase {
    func testNormalizeServerAddress() {
        XCTAssertEqual(ServerSetupViewModel.normalize("transfer.pipa.one")?.absoluteString, "https://transfer.pipa.one")
        XCTAssertEqual(ServerSetupViewModel.normalize("  https://transfer.pipa.one/some/path?x=1#f ")?.absoluteString, "https://transfer.pipa.one")
        XCTAssertEqual(ServerSetupViewModel.normalize("http://192.168.1.5:8200/")?.absoluteString, "http://192.168.1.5:8200")
        XCTAssertNil(ServerSetupViewModel.normalize("")); XCTAssertNil(ServerSetupViewModel.normalize("ftp://x.com"))
    }

    func testQRContentConfiguresServer() {
        let vm = ServerSetupViewModel()
        vm.apply(scanned: "\(AppGroup.urlScheme)://configure?server=https://t.example.com")
        XCTAssertEqual(vm.address, "https://t.example.com")
        vm.apply(scanned: "t2.example.com"); XCTAssertEqual(vm.address, "t2.example.com")
    }

    func testVersionComparison() {
        XCTAssertTrue(AppModel.isOlder("1.0.0", than: "1.2.0")); XCTAssertTrue(AppModel.isOlder("1.9", than: "1.10.0"))
        XCTAssertFalse(AppModel.isOlder("1.2.0", than: "1.2.0")); XCTAssertFalse(AppModel.isOlder("2.0.0", than: "1.9.9"))
    }

    func testDownloadPathsCannotEscapeTheirFolder() {
        XCTAssertEqual(DownloadManager.safeRelativePath("../../etc/passwd"), "etc/passwd")
        XCTAssertEqual(DownloadManager.safeRelativePath("/abs/olute.txt"), "abs/olute.txt")
        XCTAssertEqual(DownloadManager.safeRelativePath("a\\b/../c.txt"), "a/b/c.txt")
        XCTAssertEqual(DownloadManager.safeRelativePath(".."), "file")
    }

    func testChunkFileMatchesSourceBytes() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let src = dir.appendingPathComponent("src.bin"), dst = dir.appendingPathComponent("chunk.part")
        let bytes = Data((0..<10_000).map { UInt8($0 % 251) })
        try bytes.write(to: src)
        try UploadManager.writeChunk(source: src, offset: 1234, length: 5000, to: dst)
        XCTAssertEqual(try Data(contentsOf: dst), bytes.subdata(in: 1234..<6234))
        XCTAssertThrowsError(try UploadManager.writeChunk(source: src, offset: 9000, length: 5000, to: dst))   // lectura corta = error, no datos corruptos
    }

    func testSHA256StreamingMatchesKnownVector() throws {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try Data("abc".utf8).write(to: url)
        XCTAssertEqual(try Hashing.sha256(of: url), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
    }

    func testDownloadURLIsBuiltFromTokenAndPasswordGrant() {
        let c = APIClient(baseURL: URL(string: "https://t.example.com")!)
        XCTAssertEqual(c.url("/d/abc", query: [URLQueryItem(name: "dl", value: "x")]).absoluteString, "https://t.example.com/api/v1/d/abc?dl=x")
    }
}
#endif
