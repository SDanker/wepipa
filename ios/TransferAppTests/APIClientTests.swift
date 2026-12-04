import XCTest
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif
@testable import TransferApp

final class APIClientTests: XCTestCase {
    let base = URL(string: "https://t.example.com")!
    override func setUp() { MockURLProtocol.reset() }

    private func json(_ s: String) -> Data { Data(s.utf8) }

    func testDecodesSnakeCaseAndMicrosecondDates() async throws {
        MockURLProtocol.handler = { req in
            (MockURLProtocol.response(req.url!, 200), self.json("""
            {"id":"1","status":"active","title":"Fotos","total_bytes":5000000000,"seconds_remaining":86400,"download_count":2,
             "max_downloads":5,"password_protected":true,"notify_on_download":false,"expires_at":"2026-12-04T01:53:00.123456+00:00",
             "public_url":"https://t.example.com/d/abc","file_count":2}
            """))
        }
        let c = APIClient(baseURL: base, session: MockURLProtocol.session())
        let t: TransferDTO = try await c.send("GET", "/transfers/1", authenticated: false)
        XCTAssertEqual(t.totalBytes, 5_000_000_000); XCTAssertEqual(t.secondsRemaining, 86400)
        XCTAssertEqual(t.maxDownloads, 5); XCTAssertTrue(t.passwordProtected); XCTAssertNotNil(t.expiresAt)
        XCTAssertEqual(t.publicUrl, "https://t.example.com/d/abc")
    }

    func testStandardErrorEnvelopeWithArrayDetails() async {
        MockURLProtocol.handler = { req in
            (MockURLProtocol.response(req.url!, 422), self.json(#"{"error":{"code":"validation_error","message":"Datos inválidos","details":[{"loc":["body","files"],"msg":"x"}]}}"#))
        }
        let c = APIClient(baseURL: base, session: MockURLProtocol.session())
        do { _ = try await c.request("POST", "/transfers", authenticated: false); XCTFail("debía fallar") }
        catch let e as APIError { XCTAssertEqual(e.status, 422); XCTAssertEqual(e.code, "validation_error"); XCTAssertNotNil(e.details); XCTAssertTrue(e.isPermanent) }
        catch { XCTFail("\(error)") }
    }

    func testIntegrityErrorExposesFileIDs() async {
        MockURLProtocol.handler = { req in
            (MockURLProtocol.response(req.url!, 409), self.json(#"{"error":{"code":"integrity_failed","message":"m","details":{"files":["f1","f2"]}}}"#))
        }
        let c = APIClient(baseURL: base, session: MockURLProtocol.session())
        do { _ = try await c.request("POST", "/transfers/1/complete", authenticated: false); XCTFail() }
        catch let e as APIError {
            guard case .array(let ids)? = e.details?["files"] else { return XCTFail("sin details.files") }
            XCTAssertEqual(ids.compactMap(\.stringValue), ["f1", "f2"]); XCTAssertFalse(e.isPermanent)   // 409 no es definitivo
        } catch { XCTFail("\(error)") }
    }

    func testSendsClientHeadersAndTolerantRetryClassification() {
        XCTAssertFalse(APIError(status: 429, code: "rate_limited", message: "").isPermanent)
        XCTAssertFalse(APIError(status: 503, code: "x", message: "").isPermanent)
        XCTAssertTrue(APIError(status: 404, code: "x", message: "").isPermanent)
        XCTAssertTrue(APIError(status: 410, code: "x", message: "").isGone)
    }

    func test401RefreshesTokenOnceAndRetries() async throws {
        let store = RefreshTokenStore(profileID: UUID())
        store.save("sid.old-refresh")
        let session = MockURLProtocol.session()
        let auth = AuthSession(baseURL: base, store: store, session: session)
        await auth.setTokens(access: "stale", refresh: nil, expiresIn: 900)
        MockURLProtocol.handler = { req in
            let path = req.url!.path
            if path.hasSuffix("/auth/refresh") {
                return (MockURLProtocol.response(req.url!, 200), self.json(#"{"access_token":"fresh","refresh_token":"sid.new-refresh","expires_in":900,"session_id":"sid"}"#))
            }
            if req.value(forHTTPHeaderField: "Authorization") == "Bearer fresh" { return (MockURLProtocol.response(req.url!, 200), self.json(#"{"id":"u","email":"a@b.c","role":"user","email_verified":true}"#)) }
            return (MockURLProtocol.response(req.url!, 401), self.json(#"{"error":{"code":"invalid_token","message":"x"}}"#))
        }
        let c = APIClient(baseURL: base, auth: auth, session: session)
        let me: User = try await c.send("GET", "/me")
        XCTAssertEqual(me.email, "a@b.c")
        XCTAssertEqual(store.load(), "sid.new-refresh")                       // el refresh token rota
        let paths = MockURLProtocol.requests.map { $0.url!.path }
        XCTAssertEqual(paths.filter { $0.hasSuffix("/auth/refresh") }.count, 1)
        XCTAssertEqual(paths.filter { $0.hasSuffix("/me") }.count, 2)
    }

    func testRevokedSessionClearsRefreshTokenAndThrows() async {
        let store = RefreshTokenStore(profileID: UUID()); store.save("sid.revoked")
        let session = MockURLProtocol.session()
        let auth = AuthSession(baseURL: base, store: store, session: session)
        MockURLProtocol.handler = { req in (MockURLProtocol.response(req.url!, 401), self.json(#"{"error":{"code":"refresh_token_reused","message":"x"}}"#)) }
        do { _ = try await auth.token(); XCTFail() } catch let e as APIError { XCTAssertTrue(e.isUnauthenticated) } catch { XCTFail("\(error)") }
        XCTAssertNil(store.load())
        let has = await auth.hasRefreshToken
        XCTAssertFalse(has)
    }

    func testNetworkFailureDoesNotDestroySession() async {
        let store = RefreshTokenStore(profileID: UUID()); store.save("sid.keep")
        let session = MockURLProtocol.session()
        let auth = AuthSession(baseURL: base, store: store, session: session)
        MockURLProtocol.handler = { _ in throw URLError(.notConnectedToInternet) }
        do { _ = try await auth.token(); XCTFail() } catch let e as APIError { XCTAssertEqual(e.status, 0) } catch { XCTFail("\(error)") }
        XCTAssertEqual(store.load(), "sid.keep")        // sin red no se pierde la sesión
    }

    func testConcurrentTokenRequestsShareOneRefresh() async throws {
        let store = RefreshTokenStore(profileID: UUID()); store.save("sid.r")
        let session = MockURLProtocol.session()
        let auth = AuthSession(baseURL: base, store: store, session: session)
        MockURLProtocol.handler = { req in
            Thread.sleep(forTimeInterval: 0.15)
            return (MockURLProtocol.response(req.url!, 200), self.json(#"{"access_token":"t","refresh_token":"sid.r2","expires_in":900,"session_id":"sid"}"#))
        }
        let tokens = try await withThrowingTaskGroup(of: String.self) { g -> [String] in
            for _ in 0..<5 { g.addTask { try await auth.token() } }
            var out: [String] = []; for try await t in g { out.append(t) }; return out
        }
        XCTAssertEqual(Set(tokens), ["t"])
        XCTAssertEqual(MockURLProtocol.requests.count, 1)   // una sola rotación: varias llamadas no invalidan el refresh token
    }
}
