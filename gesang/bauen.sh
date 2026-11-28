#!/bin/sh
# Baut Gesang.app (eigener Kanal-Prozessor) nach gesang/build/Gesang.app.
# Aufruf: gesang/bauen.sh            (Architektur dieses Macs)
#         ARCH=x86_64 gesang/bauen.sh (Intel)
# Braucht nur die Command Line Tools (swiftc), kein Xcode.
set -e
cd "$(dirname "$0")"
ARCH=${ARCH:-$(uname -m)}
VERSION=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' ../lichtsteuerung/version.py)
mkdir -p build
printf 'let GESANG_VERSION = "%s"\n' "$VERSION" > build/Version.swift
swiftc -O -swift-version 5 -target "$ARCH-apple-macos13.0" \
  Sources/*.swift build/Version.swift -o build/Gesang \
  -framework AppKit -framework WebKit -framework AVFoundation -framework Accelerate -framework AudioToolbox \
  -framework CoreAudio -framework Network -framework CryptoKit -framework CoreImage -framework SystemConfiguration \
  -framework Security
APP=build/Gesang.app
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp build/Gesang "$APP/Contents/MacOS/Gesang"
cp -R web "$APP/Contents/Resources/web"
[ -f symbol.icns ] && cp symbol.icns "$APP/Contents/Resources/symbol.icns"
cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleExecutable</key><string>Gesang</string>
  <key>CFBundleIdentifier</key><string>de.technik-ag.gesang</string>
  <key>CFBundleName</key><string>Gesang</string>
  <key>CFBundleDisplayName</key><string>Gesang</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundleVersion</key><string>$VERSION</string>
  <key>CFBundleIconFile</key><string>symbol</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>LSAppNapIsDisabled</key><true/>
  <key>NSMicrophoneUsageDescription</key><string>Gesang bearbeitet die Kanäle vom X32 (über USB) und schickt sie zurück. Nichts wird aufgenommen oder gesendet.</string>
  <key>NSLocalNetworkUsageDescription</key><string>Damit du Gesang am Handy oder iPad im selben WLAN bedienen kannst.</string>
  <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict></plist>
EOF
codesign --force -s - "$APP"
echo "Gebaut: gesang/$APP ($ARCH, $VERSION)"
