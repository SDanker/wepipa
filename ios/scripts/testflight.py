#!/usr/bin/env python3
"""Validate production settings, archive, and optionally upload to TestFlight."""
import argparse
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]


def run(*args, capture=False):
    return subprocess.run(args, cwd=ROOT, check=True, text=True,
                          stdout=subprocess.PIPE if capture else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upload", action="store_true",
                        help="Upload the signed archive to App Store Connect.")
    parser.add_argument("--check", action="store_true",
                        help="Validate configuration without archiving.")
    parser.add_argument("--build-number", help="Override the build number for all targets.")
    args = parser.parse_args()
    generator = os.environ.get("XCODEGEN") or shutil.which("xcodegen")
    if not generator:
        sys.exit("XcodeGen is required. Install it or set XCODEGEN to its executable.")
    run(generator, "generate")
    command = ["xcodebuild", "-project", "WePipa.xcodeproj",
               "-scheme", "WePipa-Production", "-configuration", "Production",
               "-destination", "generic/platform=iOS"]
    if args.build_number:
        if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){0,2}", args.build_number):
            sys.exit("Invalid build number.")
        command.append("CURRENT_PROJECT_VERSION=" + args.build_number)
    targets = json.loads(run(*command, "-showBuildSettings", "-json", capture=True).stdout)
    app = next(item["buildSettings"] for item in targets if item["target"] == "WePipa")
    errors = []
    team = app.get("DEVELOPMENT_TEAM", "")
    bundle = app.get("PRODUCT_BUNDLE_IDENTIFIER", "")
    domain = app.get("ASSOCIATED_DOMAIN", "")
    url = urlparse(app.get("DEFAULT_SERVER_URL", ""))
    if not re.fullmatch(r"[A-Z0-9]{10}", team) or team == "ABCDE12345":
        errors.append("Set the real DEVELOPMENT_TEAM in Config/Local.xcconfig.")
    if not bundle or any(value in bundle for value in ("example", "suempresa", "$(")):
        errors.append("Set the registered BUNDLE_ID_BASE.")
    if not domain or any(value in domain for value in ("example", "suempresa", "://", "$(")):
        errors.append("Set ASSOCIATED_DOMAIN to the server hostname.")
    if url.scheme != "https" or not url.hostname or any(
            value in url.hostname for value in ("example", "suempresa")):
        errors.append("Set DEFAULT_SERVER_URL using https:/$()/your-host in xcconfig.")
    if app.get("APNS_ENV") != "production" or app.get("APS_ENVIRONMENT") != "production":
        errors.append("TestFlight requires production APNs.")
    if app.get("ALLOW_INSECURE_HTTP") != "NO":
        errors.append("Disable ALLOW_INSECURE_HTTP for production.")
    if errors:
        sys.exit("\n".join(errors))
    print(f"Production: {bundle}, team {team}, server {url.geturl()}", flush=True)
    if args.check:
        return
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    archive = build / ("WePipa-" + app["CURRENT_PROJECT_VERSION"] + ".xcarchive")
    if archive.exists():
        sys.exit(f"Archive already exists: {archive}. Use a new --build-number.")
    run(*command, "-allowProvisioningUpdates", "-archivePath", str(archive), "archive")
    options = build / "ExportOptions.plist"
    with options.open("wb") as stream:
        plistlib.dump({
            "method": "app-store-connect",
            "destination": "upload" if args.upload else "export",
            "teamID": team,
            "signingStyle": "automatic",
            "uploadSymbols": True,
            "manageAppVersionAndBuildNumber": False,
        }, stream)
    run("xcodebuild", "-exportArchive", "-archivePath", str(archive),
        "-exportOptionsPlist", str(options), "-exportPath",
        str(build / ("export-" + app["CURRENT_PROJECT_VERSION"])),
        "-allowProvisioningUpdates")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
