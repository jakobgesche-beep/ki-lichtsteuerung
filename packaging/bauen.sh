#!/bin/sh
# Baut die Mac-App und legt DMG und ZIP in dist/ ab.
# Aufruf: packaging/bauen.sh arm64   (oder intel)
set -e
cd "$(dirname "$0")/.."
ARCH=${1:-arm64}
PYTHON=${PYTHON:-.venv/bin/python}
rm -rf build dist
"$PYTHON" -m PyInstaller --noconfirm --clean --log-level WARN packaging/Lichtsteuerung.spec
APP=dist/Lichtsteuerung.app
# Gesang (eigenes Programm für den Kanal-Prozessor) kommt mit in die App und wird mit ihr aktualisiert
GESANG_ARCH=$ARCH
[ "$ARCH" = intel ] && GESANG_ARCH=x86_64
ARCH="$GESANG_ARCH" gesang/bauen.sh
cp -R gesang/build/Gesang.app "$APP/Contents/Resources/Gesang.app"
# Ohne Apple-Entwicklerkonto: Ad-hoc-Signatur. Apple-Silicon-Macs verlangen sie.
codesign --force --deep -s - "$APP"
codesign --verify --deep "$APP"
plutil -extract CFBundleShortVersionString raw "$APP/Contents/Info.plist" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$'
DATEN="$(mktemp -d)"
if ! LICHT_DATEN="$DATEN" "$APP/Contents/MacOS/Lichtsteuerung" --selbsttest --port 8391; then
  echo "Selbsttest fehlgeschlagen. Logbuch:"; tail -40 "$DATEN/logbuch.txt" 2>/dev/null; exit 1
fi
if ! "$APP/Contents/Resources/Gesang.app/Contents/MacOS/Gesang" --selbsttest; then
  echo "Selbsttest von Gesang fehlgeschlagen."; exit 1
fi
ditto -c -k --keepParent "$APP" "dist/Lichtsteuerung-$ARCH.zip"
mkdir dist/dmg
cp -R "$APP" dist/dmg/
ln -s /Applications dist/dmg/Programme
# hdiutil scheitert auf den Bau-Rechnern bei GitHub manchmal ohne eigenen Fehler („Resource busy“, v2.5.6 Intel):
# bis zu 3 Versuche
for versuch in 1 2 3; do
  if hdiutil create -volname Lichtsteuerung -srcfolder dist/dmg -format UDZO "dist/Lichtsteuerung-$ARCH.dmg"; then break; fi
  rm -f "dist/Lichtsteuerung-$ARCH.dmg"
  if [ "$versuch" = 3 ]; then echo "hdiutil ging dreimal nicht"; exit 1; fi
  echo "hdiutil ging nicht (Versuch $versuch), in 15 s noch einmal"; sleep 15
done
rm -rf dist/dmg
ls -la dist/*.zip dist/*.dmg
