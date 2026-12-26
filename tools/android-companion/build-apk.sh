#!/bin/sh
# Build the REDMI K90 dual-boot Android companion APK with Android SDK CLI tools only (no Gradle).
set -eu

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
OUT_DIR="$REPO_ROOT/out/android-companion"

while [ $# -gt 0 ]; do
    case "$1" in
        -o|--out)
            OUT_DIR="$2"
            shift 2
            ;;
        *)
            echo "usage: $0 [-o OUT_DIR]" >&2
            exit 2
            ;;
    esac
done

SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
if [ -z "$SDK" ] || [ ! -d "$SDK" ]; then
    echo "build-apk.sh: set ANDROID_HOME to an Android SDK directory" >&2
    exit 1
fi

PLATFORM_DIR="$(ls -d "$SDK"/platforms/android-* 2>/dev/null | sort -V | tail -n 1 || true)"
JAR="$PLATFORM_DIR/android.jar"
if [ ! -f "$JAR" ]; then
    echo "build-apk.sh: android.jar not found under $SDK/platforms" >&2
    exit 1
fi

BT_DIR="$(ls -d "$SDK"/build-tools/* 2>/dev/null | sort -V | tail -n 1 || true)"
if [ ! -d "$BT_DIR" ]; then
    echo "build-apk.sh: build-tools not found under $SDK/build-tools" >&2
    exit 1
fi

find_tool() {
    for cand in "$BT_DIR/$1" "$BT_DIR/$1.bat" "$BT_DIR/$1.exe"; do
        if [ -f "$cand" ]; then
            printf '%s\n' "$cand"
            return 0
        fi
    done
    echo "build-apk.sh: missing $1 in $BT_DIR" >&2
    return 1
}

AAPT2="$(find_tool aapt2)"
D8="$(find_tool d8)"
ZIPALIGN="$(find_tool zipalign)"
APKSIGNER="$(find_tool apksigner)"

VERSION_NAME="${VERSION_NAME:-$(git -C "$REPO_ROOT" describe --tags --match 'v[0-9]*' --dirty 2>/dev/null | sed 's/^v//' || true)}"
[ -n "$VERSION_NAME" ] || VERSION_NAME="0.1.0-dev"
VERSION_CODE="${VERSION_CODE:-$(git -C "$REPO_ROOT" rev-list --count HEAD 2>/dev/null || echo 1)}"

mkdir -p "$OUT_DIR"
WORK="$(mktemp -d "$OUT_DIR/work.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

mkdir -p "$WORK/gen" "$WORK/classes" "$WORK/dex"

"$AAPT2" compile --dir "$SCRIPT_DIR/res" -o "$WORK/res.zip"
"$AAPT2" link \
    -o "$WORK/unsigned.apk" \
    -I "$JAR" \
    --manifest "$SCRIPT_DIR/AndroidManifest.xml" \
    --java "$WORK/gen" \
    --version-code "$VERSION_CODE" \
    --version-name "$VERSION_NAME" \
    "$WORK/res.zip"

javac --release 11 -Xlint:-options -cp "$JAR" -d "$WORK/classes" \
    "$WORK/gen/org/hackios/k90/companion/R.java" \
    "$SCRIPT_DIR/src/org/hackios/k90/companion/RootCommands.java" \
    "$SCRIPT_DIR/src/org/hackios/k90/companion/MainActivity.java"

find "$WORK/classes" -name '*.class' > "$WORK/dex-args.txt"
"$D8" --lib "$JAR" --min-api 29 --output "$WORK/dex" "@$WORK/dex-args.txt"

(cd "$WORK/dex" && zip -q -j "$WORK/unsigned.apk" classes*.dex)
"$ZIPALIGN" -f 4 "$WORK/unsigned.apk" "$WORK/aligned.apk"

KEYSTORE="$OUT_DIR/debug.keystore"
if [ ! -f "$KEYSTORE" ]; then
    keytool -genkeypair \
        -keystore "$KEYSTORE" \
        -storepass android \
        -keypass android \
        -alias k90debug \
        -keyalg RSA \
        -keysize 2048 \
        -validity 10000 \
        -dname "CN=HackiOS K90 Debug" >/dev/null 2>&1
fi

APK_OUT="$OUT_DIR/k90-companion.apk"
"$APKSIGNER" sign \
    --ks "$KEYSTORE" \
    --ks-pass pass:android \
    --key-pass pass:android \
    --out "$APK_OUT" \
    "$WORK/aligned.apk"

"$APKSIGNER" verify "$APK_OUT"
echo "build-apk.sh: built $APK_OUT (version $VERSION_NAME / $VERSION_CODE)"
