import XCTest

/// Pruebas de interfaz: se ejecutan en simulador (iPhone y iPad) con `xcodebuild test` o desde Xcode.
final class LaunchUITests: XCTestCase {
    var app: XCUIApplication!

    override func setUp() {
        continueAfterFailure = false
        app = XCUIApplication()
    }

    private func launch(language: String) {
        app.launchArguments = ["-uitest-reset", "-AppleLanguages", "(\(language))"]
        app.launch()
    }

    func testFirstLaunchShowsServerSetup() {
        launch(language: "es")
        XCTAssertTrue(app.textFields["server.address"].waitForExistence(timeout: 10))
        XCTAssertTrue(app.buttons["server.validate"].exists)
        XCTAssertFalse(app.buttons["server.validate"].isEnabled)   // sin dirección no se puede validar
        XCTAssertEqual(app.buttons["server.validate"].label, "Validar servidor")
    }

    func testFirstLaunchUsesEnglishWhenPreferred() {
        launch(language: "en")
        let validate = app.buttons["server.validate"]
        XCTAssertTrue(validate.waitForExistence(timeout: 10))
        XCTAssertEqual(validate.label, "Validate server")
    }

    func testInvalidAddressShowsAnError() {
        launch(language: "es")
        let field = app.textFields["server.address"]
        XCTAssertTrue(field.waitForExistence(timeout: 10))
        field.tap(); field.typeText("::::")
        app.buttons["server.validate"].tap()
        XCTAssertTrue(app.images["exclamationmark.triangle.fill"].waitForExistence(timeout: 5))
    }

    func testLaunchPerformance() throws {
        if #available(iOS 17.0, *) { measure(metrics: [XCTApplicationLaunchMetric()]) { XCUIApplication().launch() } }
    }
}
