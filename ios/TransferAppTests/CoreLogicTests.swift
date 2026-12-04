import XCTest
@testable import TransferApp

final class ChunkPlannerTests: XCTestCase {
    func testWalksFilesSequentiallyFromConfirmedOffsets() {
        let sizes: [Int64] = [10, 25, 0, 7]
        var offsets: [Int64] = [0, 0, 0, 0]
        var seen: [ChunkPlanner.Chunk] = []
        while let c = ChunkPlanner.next(sizes: sizes, offsets: offsets, chunkSize: 10) {
            seen.append(c); offsets[c.fileIndex] += Int64(c.length)
        }
        XCTAssertEqual(seen, [
            .init(fileIndex: 0, offset: 0, length: 10),
            .init(fileIndex: 1, offset: 0, length: 10), .init(fileIndex: 1, offset: 10, length: 10), .init(fileIndex: 1, offset: 20, length: 5),
            .init(fileIndex: 3, offset: 0, length: 7)])
        XCTAssertEqual(offsets, sizes)
    }

    func testResumesFromServerOffsetAndNeverExceedsFileSize() {
        let c = ChunkPlanner.next(sizes: [100], offsets: [95], chunkSize: 50)
        XCTAssertEqual(c, .init(fileIndex: 0, offset: 95, length: 5))
        XCTAssertNil(ChunkPlanner.next(sizes: [100], offsets: [100], chunkSize: 50))
    }

    func testChunkSizeSmallerOnCellularAndBoundedByServer() {
        XCTAssertEqual(ChunkPlanner.chunkSize(serverMax: 64 << 20, cellular: true), 8 << 20)
        XCTAssertEqual(ChunkPlanner.chunkSize(serverMax: 64 << 20, cellular: false), 32 << 20)
        XCTAssertEqual(ChunkPlanner.chunkSize(serverMax: 4 << 20, cellular: false), 4 << 20)   // el servidor manda
        XCTAssertEqual(ChunkPlanner.chunkSize(serverMax: 10, cellular: false), 1 << 20)         // mínimo razonable
    }
}

final class FormatterTests: XCTestCase {
    func testBytes() {
        XCTAssertEqual(Fmt.bytes(0), "0 B"); XCTAssertEqual(Fmt.bytes(1023), "1023 B")
        XCTAssertEqual(Fmt.bytes(1536), "1.5 KB"); XCTAssertEqual(Fmt.bytes(50 * 1024 * 1024 * 1024), "50.0 GB")
        XCTAssertEqual(Fmt.bytes(2_000_000_000_000), "1.8 TB")
    }
    func testDuration() {
        XCTAssertEqual(Fmt.duration(59), "59s"); XCTAssertEqual(Fmt.duration(75), "1min 15s")
        XCTAssertEqual(Fmt.duration(3700), "1h 1min"); XCTAssertEqual(Fmt.duration(90061), "1d 1h")
        XCTAssertEqual(Fmt.duration(.infinity), "–"); XCTAssertEqual(Fmt.duration(-1), "–")
    }
    func testExpiryLabels() {
        XCTAssertEqual(Fmt.expiry(seconds: 3600, spanish: true), "1 hora"); XCTAssertEqual(Fmt.expiry(seconds: 21600, spanish: false), "6 hours")
        XCTAssertEqual(Fmt.expiry(seconds: 604800, spanish: true), "7 días"); XCTAssertEqual(Fmt.expiry(seconds: 86400, spanish: false), "1 day")
    }
    func testPercentClamps() { XCTAssertEqual(Fmt.percent(1.7), "100%"); XCTAssertEqual(Fmt.percent(-1), "0%"); XCTAssertEqual(Fmt.percent(0.426), "43%") }
}

final class DateParserTests: XCTestCase {
    func testPythonStyleTimestamps() {
        let ref = Date(timeIntervalSince1970: 1_796_349_180)   // 2026-12-04T01:53:00Z
        for s in ["2026-12-04T01:53:00+00:00", "2026-12-04T01:53:00Z", "2026-12-04T01:53:00.123456+00:00", "2026-12-04T01:53:00.5Z"] {
            let d = DateParser.parse(s)
            XCTAssertNotNil(d, s)
            XCTAssertEqual(d!.timeIntervalSince1970, ref.timeIntervalSince1970, accuracy: 1.0, s)
        }
        XCTAssertNil(DateParser.parse("ayer"))
    }
}

final class DeepLinkTests: XCTestCase {
    func testUniversalLink() {
        let l = DeepLink.parse(URL(string: "https://transfer.example.com/d/AbC-123_xyz")!, scheme: "transferapp")
        XCTAssertEqual(l, .receive(server: URL(string: "https://transfer.example.com")!, token: "AbC-123_xyz"))
        let p = DeepLink.parse(URL(string: "https://host:8443/d/tok")!, scheme: "transferapp")
        XCTAssertEqual(p, .receive(server: URL(string: "https://host:8443")!, token: "tok"))
    }
    func testRejectsOtherPathsAndHostileTokens() {
        for u in ["https://x.com/", "https://x.com/api/v1/config", "https://x.com/d/", "https://x.com/d/a/b", "https://x.com/d/../etc", "https://x.com/d/a%20b"] {
            XCTAssertNil(DeepLink.parse(URL(string: u)!, scheme: "transferapp"), u)
        }
    }
    func testCustomSchemeRoutes() {
        XCTAssertEqual(DeepLink.parse(URL(string: "transferapp://configure?server=https://t.example.com")!, scheme: "transferapp"), .configure(server: URL(string: "https://t.example.com")!))
        XCTAssertEqual(DeepLink.parse(URL(string: "transferapp://d?server=https://t.example.com&token=abc")!, scheme: "transferapp"), .receive(server: URL(string: "https://t.example.com")!, token: "abc"))
        XCTAssertEqual(DeepLink.parse(URL(string: "transferapp://send")!, scheme: "transferapp"), .tab("send"))
        XCTAssertNil(DeepLink.parse(URL(string: "transferapp://evil")!, scheme: "transferapp"))
        XCTAssertNil(DeepLink.parse(URL(string: "otherapp://send")!, scheme: "transferapp"))
        XCTAssertNil(DeepLink.parse(URL(string: "transferapp://d?server=https://t.example.com&token=a/../b")!, scheme: "transferapp"))
    }
}

final class SharedStoreTests: XCTestCase {
    func testProfileStoreRoundTripAndActive() {
        let d = UserDefaults(suiteName: "test.\(UUID().uuidString)")!
        XCTAssertTrue(ProfileStore.load(defaults: d).isEmpty)
        let a = ServerProfile(id: UUID(), name: "A", url: URL(string: "https://a.example.com")!, lastUsed: Date(timeIntervalSince1970: 100))
        let b = ServerProfile(id: UUID(), name: "B", url: URL(string: "https://b.example.com")!, lastUsed: Date(timeIntervalSince1970: 200))
        ProfileStore.save([a, b], defaults: d)
        XCTAssertEqual(ProfileStore.load(defaults: d), [a, b])
        XCTAssertEqual(ProfileStore.active(defaults: d), a)           // sin activo explícito: el primero
        ProfileStore.setActive(b.id, defaults: d)
        XCTAssertEqual(ProfileStore.active(defaults: d), b)
    }
    func testWidgetSnapshotRoundTripHasNoSecrets() throws {
        let d = UserDefaults(suiteName: "test.\(UUID().uuidString)")!
        var s = WidgetSnapshot.placeholder
        s.updatedAt = Date(timeIntervalSince1970: 1_800_000_000)   // el formato ISO-8601 no guarda fracciones de segundo
        s.save(defaults: d)
        XCTAssertEqual(WidgetSnapshot.load(defaults: d), s)
        var later = s; later.updatedAt = s.updatedAt.addingTimeInterval(60)
        XCTAssertTrue(later.sameContent(as: s))                         // solo cambió la hora: no recargar widgets
        later.activeCount += 1
        XCTAssertFalse(later.sameContent(as: s)); XCTAssertFalse(s.sameContent(as: nil))
        let json = String(data: try JSONEncoder.iso.encode(s), encoding: .utf8)!
        for forbidden in ["token", "password", "secret"] { XCTAssertFalse(json.lowercased().contains(forbidden)) }
    }
    func testOutboxManifestNeverContainsPassword() throws {
        let m = OutboxManifest(id: UUID(), profileID: UUID(), createdAt: Date(), title: "t", message: nil, expiresInSeconds: 3600, hasPassword: true,
                               files: [OutboxFile(name: "a.pdf", relativePath: "a.pdf", size: 1, mime: nil, storedName: "x-a.pdf")])
        let json = String(data: try JSONEncoder.iso.encode(m), encoding: .utf8)!
        XCTAssertTrue(json.contains("hasPassword")); XCTAssertFalse(json.contains("\"password\""))
        XCTAssertEqual(try JSONDecoder.iso.decode(OutboxManifest.self, from: JSONEncoder.iso.encode(m)).files.first?.storedName, "x-a.pdf")
    }
    func testJobRecordTotals() {
        let f = { (size: Int64, off: Int64) in UploadFileRecord(id: UUID(), name: "n", relativePath: "n", size: size, mime: nil, localName: "l", sha256: nil, serverFileID: nil, offset: off) }
        let j = UploadJobRecord(id: UUID(), profileID: UUID(), title: nil, message: nil, senderName: nil, senderEmail: nil, recipientEmail: nil, expiresInSeconds: nil,
                                maxDownloads: nil, notifyOnDownload: false, hasPassword: false, state: .uploading, files: [f(100, 40), f(50, 50)], serverTransferID: nil,
                                publicURL: nil, expiresAt: nil, createdAt: Date(), error: nil, attempts: 0, salt: 0, hashingProgress: 0)
        XCTAssertEqual(j.totalBytes, 150); XCTAssertEqual(j.confirmedBytes, 90); XCTAssertEqual(j.displayTitle, "n")
        XCTAssertTrue(j.state.isActive); XCTAssertFalse(JobState.failed.isActive)
    }
}
