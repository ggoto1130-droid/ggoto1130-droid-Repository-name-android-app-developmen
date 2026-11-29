#!/usr/bin/env bash
set -euo pipefail

REPOSITORY_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
UPSTREAM_DIR="${MELONDS_SOURCE_DIR:-$REPOSITORY_ROOT/melonDS-android}"
UPSTREAM_COMMIT="909647ba95ce903797e0112fedae570732bfd9cc"
EXPECTED_SIGNER="51536aa58450ee2218b6cea8cf9acde14141c2488d6fb0525e5e585024b7fa06"
SDK="${ANDROID_SDK_ROOT:-${ANDROID_HOME:-}}"
BUILD_TOOLS="${SDK}/build-tools/36.0.0"

if [[ -z "${POKEMON_ROM_PATH:-}" ]]; then
  echo "Set POKEMON_ROM_PATH to the private White 2 NDS image." >&2
  exit 1
fi
if [[ -z "${POKEMON_KEYSTORE:-}" || -z "${POKEMON_KEYSTORE_PASSWORD:-}" || -z "${POKEMON_KEY_ALIAS:-}" || -z "${POKEMON_KEY_PASSWORD:-}" ]]; then
  echo "Set POKEMON_KEYSTORE, POKEMON_KEYSTORE_PASSWORD, POKEMON_KEY_ALIAS, and POKEMON_KEY_PASSWORD for a stable signed release." >&2
  exit 1
fi

# Never build a nominal release without all requested private inputs.
: "${POKEMON_ROM_SHA256:?English ROM hash required}"
: "${POKEMON_COMPLETED_SAVE_PATH:?Verified completed save required}"
: "${POKEMON_COMPLETED_SAVE_SHA256:?Completed save hash required}"
[[ -x "$BUILD_TOOLS/apksigner" && -x "$BUILD_TOOLS/aapt2" ]] || { echo "Android SDK build-tools 36.0.0 required" >&2; exit 1; }
export POKEMON_ROM_PATH="$(realpath "$POKEMON_ROM_PATH")"
export POKEMON_COMPLETED_SAVE_PATH="$(realpath "$POKEMON_COMPLETED_SAVE_PATH")"
export POKEMON_KEYSTORE="$(realpath "$POKEMON_KEYSTORE")"
python3 - <<'PY'
import os, hashlib
from pathlib import Path
p = Path(os.environ["POKEMON_ROM_PATH"])
with p.open("rb") as f:
    h = f.read(16)
if h[12:16] != b"IRDO":
    raise SystemExit("Release requires the original English IRDO game image.")
s = Path(os.environ["POKEMON_COMPLETED_SAVE_PATH"])
if s.stat().st_size != 524288 or hashlib.sha256(s.read_bytes()).hexdigest() != os.environ["POKEMON_COMPLETED_SAVE_SHA256"].lower():
    raise SystemExit("Completed save size or hash mismatch.")
PY

if [[ ! -d "$UPSTREAM_DIR/.git" ]]; then
  git clone --recurse-submodules https://github.com/rafaelvcaetano/melonDS-android.git "$UPSTREAM_DIR"
fi

UPSTREAM_DIR="$(realpath "$UPSTREAM_DIR")"
[[ -z "$(git -C "$UPSTREAM_DIR" status --porcelain)" ]] || { echo "Use a clean private source checkout; refusing to overwrite changes." >&2; exit 1; }
git -C "$UPSTREAM_DIR" fetch --recurse-submodules origin "$UPSTREAM_COMMIT"
git -C "$UPSTREAM_DIR" checkout --detach "$UPSTREAM_COMMIT"
git -C "$UPSTREAM_DIR" submodule update --init --recursive

POKEMON_PRIVATE_RELEASE=1 MELONDS_SOURCE_DIR="$UPSTREAM_DIR" python3 "$REPOSITORY_ROOT/scripts/apply_overlay.py"

# Keep signing credentials out of the repository and remove the temporary properties.
umask 077
if [[ -e "$UPSTREAM_DIR/local.properties" ]]; then
  echo "Use a fresh checkout without local.properties; preserve your existing file." >&2
  exit 1
fi
trap 'rm -f "$UPSTREAM_DIR/local.properties"' EXIT
UPSTREAM_DIR="$UPSTREAM_DIR" POKEMON_KEYSTORE="$POKEMON_KEYSTORE" \
POKEMON_KEYSTORE_PASSWORD="$POKEMON_KEYSTORE_PASSWORD" \
POKEMON_KEY_ALIAS="$POKEMON_KEY_ALIAS" \
POKEMON_KEY_PASSWORD="$POKEMON_KEY_PASSWORD" \
python3 - <<'PY'
import os
from pathlib import Path

def prop(value: str) -> str:
    return value.replace("\\", "\\\\").replace(":", "\\:").replace("=", "\\=")

path = Path(os.environ["UPSTREAM_DIR"]) / "local.properties"
path.write_text(
    "\n".join((
        f"MELONDS_KEYSTORE={prop(os.environ['POKEMON_KEYSTORE'])}",
        f"MELONDS_KEYSTORE_PASSWORD={prop(os.environ['POKEMON_KEYSTORE_PASSWORD'])}",
        f"MELONDS_KEY_ALIAS={prop(os.environ['POKEMON_KEY_ALIAS'])}",
        f"MELONDS_KEY_PASSWORD={prop(os.environ['POKEMON_KEY_PASSWORD'])}",
        "",
    )),
    encoding="utf-8",
)
PY

cd "$UPSTREAM_DIR"
bash ./gradlew :app:assembleGitHubProdRelease

APK_PATH="$UPSTREAM_DIR/app/build/outputs/apk/gitHubProd/release/app-gitHub-prod-release.apk"
if [[ ! -s "$APK_PATH" ]]; then
  echo "Gradle did not create the expected release APK: $APK_PATH" >&2
  exit 1
fi
"$BUILD_TOOLS/apksigner" verify --verbose --print-certs "$APK_PATH" > "$UPSTREAM_DIR/apk-signature-verification.txt"
grep -Fq "Signer #1 certificate SHA-256 digest: $EXPECTED_SIGNER" "$UPSTREAM_DIR/apk-signature-verification.txt" || { echo "Signing certificate differs from installed AudioFix; refusing release." >&2; exit 1; }
badging="$("$BUILD_TOOLS/aapt2" dump badging "$APK_PATH")"
grep -Fq "package: name='org.syun.pokemonw2.audiofixed' versionCode='5' versionName='1.0.4" <<< "$badging"
python3 - "$APK_PATH" <<'PY'
import hashlib, os, sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as apk:
    if apk.testzip() is not None:
        raise SystemExit("APK ZIP integrity failure")
    for name, key in [("assets/bundled/pokemon_white2.nds", "POKEMON_ROM_SHA256"), ("assets/bundled/completed.sav", "POKEMON_COMPLETED_SAVE_SHA256")]:
        with apk.open(name) as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        if digest != os.environ[key].lower():
            raise SystemExit(f"APK embedded asset mismatch: {name}")
    if not any(n.startswith("lib/arm64-v8a/") and n.endswith(".so") for n in apk.namelist()):
        raise SystemExit("Missing ARM64 native libraries")
print("APK data integrity passed.")
PY
sha256sum "$APK_PATH"
printf 'APK: %s\n' "$APK_PATH"
stat --printf='Size: %s bytes\n' "$APK_PATH"
