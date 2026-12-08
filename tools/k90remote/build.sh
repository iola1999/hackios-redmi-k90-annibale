#!/bin/sh
# Build the SwiftPM package and install the binary into out/K90Remote.app.
set -e

ROOT=$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd)
PKG="$ROOT/tools/k90remote"
APP="$ROOT/out/K90Remote.app"

swift build -c release --package-path "$PKG"

# The icon only regenerates when the drawing script is newer than the icns.
if [ ! -f "$PKG/.build/AppIcon.icns" ] || [ "$PKG/make-icon.swift" -nt "$PKG/.build/AppIcon.icns" ]; then
	swift "$PKG/make-icon.swift" "$PKG/.build/AppIcon.iconset" >/dev/null
	iconutil -c icns "$PKG/.build/AppIcon.iconset" -o "$PKG/.build/AppIcon.icns"
fi

# orientprobe travels inside the bundle so the app can redeploy it by itself
# after a reflash wiped /private/var/tmp (see RemoteModel.ensureProbe).
xcrun clang -arch arm64 -isysroot "$(xcrun --sdk iphoneos --show-sdk-path)" \
	-miphoneos-version-min=15.0 -O2 "$PKG/orientprobe.c" -o "$PKG/.build/orientprobe"

mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$PKG/.build/release/K90Remote" "$APP/Contents/MacOS/K90Remote"
cp "$PKG/.build/orientprobe" "$APP/Contents/Resources/orientprobe"
# macOS kills the bundled binary when the signature expects sealed resources
# the ad-hoc link-time signature never wrote (AMSI: Invalid Page).
# Re-signing strips the stale resource rule and embeds the plist.
codesign --force --sign - --identifier com.annibale.k90remote "$APP/Contents/MacOS/K90Remote"
cp "$PKG/.build/AppIcon.icns" "$APP/Contents/Resources/AppIcon.icns"

cat > "$APP/Contents/Info.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>CFBundleExecutable</key>
	<string>K90Remote</string>
	<key>CFBundleIconFile</key>
	<string>AppIcon</string>
	<key>CFBundleIdentifier</key>
	<string>com.annibale.k90remote</string>
	<key>CFBundleName</key>
	<string>K90Remote</string>
	<key>CFBundlePackageType</key>
	<string>APPL</string>
	<key>CFBundleShortVersionString</key>
	<string>1</string>
	<key>LSMinimumSystemVersion</key>
	<string>15.0</string>
	<key>NSPrincipalClass</key>
	<string>NSApplication</string>
</dict>
</plist>
EOF

# Install into /Applications, replacing whatever is there. rsync --delete keeps
# the copy exact without touching unrelated files in /Applications.
INSTALLED="/Applications/K90Remote.app"
rsync -a --delete "$APP/" "$INSTALLED/"

# LaunchServices caches icons per registration; the bundle spent its early
# life iconless, so force re-registration or the stale blank icon sticks.
LSREGISTER="/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"
"$LSREGISTER" -f "$INSTALLED" 2>/dev/null || true
touch "$INSTALLED"

echo "built $APP"
echo "installed $INSTALLED"
