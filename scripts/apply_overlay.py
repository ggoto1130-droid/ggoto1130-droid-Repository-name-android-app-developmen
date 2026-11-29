#!/usr/bin/env python3
"""Apply the standalone launcher overlay to a clean melonDS Android checkout."""

from pathlib import Path
import os
import re
import shutil
import sys
import xml.etree.ElementTree as ET
import hashlib

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = Path(os.environ.get("MELONDS_SOURCE_DIR", "melonDS-android"))
ANDROID = "http://schemas.android.com/apk/res/android"
TOOLS = "http://schemas.android.com/tools"
ET.register_namespace("android", ANDROID)
ET.register_namespace("tools", TOOLS)


def android(name: str) -> str:
    return f"{{{ANDROID}}}{name}"


def main() -> None:
    manifest = UPSTREAM / "app/src/main/AndroidManifest.xml"
    app_gradle = UPSTREAM / "app/build.gradle.kts"
    strings = UPSTREAM / "app/src/main/res/values/strings.xml"
    debug_strings = UPSTREAM / "app/src/debug/res/values/strings.xml"
    app_config = UPSTREAM / "buildSrc/src/main/kotlin/AppConfig.kt"
    version_catalog = UPSTREAM / "gradle/libs.versions.toml"
    if not manifest.is_file() or not app_gradle.is_file() or not strings.is_file() or not debug_strings.is_file() or not app_config.is_file() or not version_catalog.is_file():
        raise SystemExit(f"Not a melonDS Android source checkout: {UPSTREAM}")

    tree = ET.parse(manifest)
    root = tree.getroot()
    application = root.find("application")
    if application is None:
        raise SystemExit("AndroidManifest.xml has no application element")

    for activity in list(application.findall("activity")):
        name = activity.get(android("name"), "")
        if name in (".ui.romlist.RomListActivity", "me.magnum.melonds.ui.romlist.RomListActivity"):
            for intent_filter in list(activity.findall("intent-filter")):
                actions = {node.get(android("name")) for node in intent_filter.findall("action")}
                categories = {node.get(android("name")) for node in intent_filter.findall("category")}
                if "android.intent.action.MAIN" in actions and "android.intent.category.LAUNCHER" in categories:
                    activity.remove(intent_filter)
            activity.set(android("exported"), "false")

    for activity in list(application.findall("activity")):
        if activity.get(android("name")) == "org.syun.pokemonw2.StandaloneLauncherActivity":
            application.remove(activity)
    launcher = ET.SubElement(application, "activity", {
        android("name"): "org.syun.pokemonw2.StandaloneLauncherActivity",
        android("theme"): "@style/SplashTheme",
        android("exported"): "true",
    })
    intent_filter = ET.SubElement(launcher, "intent-filter")
    ET.SubElement(intent_filter, "action", {android("name"): "android.intent.action.MAIN"})
    ET.SubElement(intent_filter, "category", {android("name"): "android.intent.category.LAUNCHER"})

    for provider in list(application.findall("provider")):
        if provider.get(android("name")) == "org.syun.pokemonw2.GameProvider":
            application.remove(provider)
    ET.SubElement(application, "provider", {
        android("name"): "org.syun.pokemonw2.GameProvider",
        android("authorities"): "${applicationId}.game",
        android("exported"): "false",
        android("grantUriPermissions"): "true",
    })

    ET.indent(tree, space="    ")
    tree.write(manifest, encoding="utf-8", xml_declaration=True)
    with manifest.open("a", encoding="utf-8") as output:
        output.write("\n")

    gradle = app_gradle.read_text(encoding="utf-8")
    # Keep the test namespace for existing CI upgrade fixtures. The user's
    # installed AudioFix APK has its own permanent package and signing key.
    release_build = os.environ.get("POKEMON_PRIVATE_RELEASE") == "1"
    package_id = "org.syun.pokemonw2.audiofixed" if release_build else "org.syun.pokemonw2.standalone"
    gradle, changed_id = re.subn(r'applicationId\s*=\s*"[^"]+"', f'applicationId = "{package_id}"', gradle, count=1)
    gradle, changed_version_code = re.subn(r'versionCode\s*=\s*AppConfig\.versionCode', 'versionCode = 6', gradle, count=1)
    gradle, changed_version_name = re.subn(r'versionName\s*=\s*AppConfig\.versionName', 'versionName = "1.0.5"', gradle, count=1)
    gradle, changed_debug_suffix = re.subn(r'(?m)^\s+applicationIdSuffix\s*=\s*"\.dev"\s*\n', '', gradle, count=1)
    # Source-only CI runs on x86_64 virtual Android devices. Keep ARM64-only
    # release builds for the physical Pixel 8 and never mix QA and private assets.
    qa_build = not release_build and os.environ.get("ALLOW_MISSING_ROM") == "1" and not os.environ.get("POKEMON_ROM_PATH")
    abi_filter = 'abiFilters.addAll(listOf("arm64-v8a", "x86_64"))' if qa_build else 'abiFilters.add("arm64-v8a")'
    gradle, changed_abis = re.subn(
        r'abiFilters\.addAll\(listOf\("arm64-v8a", "x86_64"\)\)',
        abi_filter,
        gradle,
        count=1,
    )
    gradle, removed_32bit_abi = re.subn(r'(?m)^\s*abiFilters\.add\("armeabi-v7a"\)\s*\n', '', gradle, count=1)
    if (changed_id, changed_version_code, changed_version_name, changed_debug_suffix, changed_abis, removed_32bit_abi) != (1, 1, 1, 1, 1, 1):
        raise SystemExit("Could not safely update the application ID and version")
    app_gradle.write_text(gradle, encoding="utf-8")

    strings_xml = strings.read_text(encoding="utf-8")
    strings_xml, changed_label = re.subn(
        r'(<string\s+name="app_name"[^>]*>).*?(</string>)',
        r'\1ポケモン ホワイト2\2',
        strings_xml,
        count=1,
        flags=re.DOTALL,
    )
    if changed_label != 1:
        raise SystemExit("Could not find the app_name resource")
    strings.write_text(strings_xml, encoding="utf-8")

    debug_strings_xml = debug_strings.read_text(encoding="utf-8")
    debug_strings_xml, changed_debug_label = re.subn(
        r'(<string\s+name="app_name"[^>]*>).*?(</string>)',
        r'\1ポケモン ホワイト2\2',
        debug_strings_xml,
        count=1,
        flags=re.DOTALL,
    )
    if changed_debug_label != 1:
        raise SystemExit("Could not find the debug app_name resource")
    debug_strings.write_text(debug_strings_xml, encoding="utf-8")

    config = app_config.read_text(encoding="utf-8")
    config, changed_sdk = re.subn(r'const val compileSdkVersion = \d+', 'const val compileSdkVersion = 36', config, count=1)
    config, changed_target = re.subn(
        r'const val targetSdkVersion = compileSdkVersion',
        'const val targetSdkVersion = 36',
        config,
        count=1,
    )
    if (changed_sdk != 1 or changed_target not in (0, 1)):
        raise SystemExit("Could not safely configure the app for Android 16")
    app_config.write_text(config, encoding="utf-8")

    catalog = version_catalog.read_text(encoding="utf-8")
    compatible_versions = {
        "composeBom": ("2026.08.00", "2026.06.00"),
        "core": ("1.19.0", "1.18.0"),
        "lifecycleViewModel": ("2.11.0", "2.10.0"),
        "okHttp": ("5.5.0", "5.4.0"),
    }
    for name, (current, compatible) in compatible_versions.items():
        catalog, changed = re.subn(
            rf'(?m)^({re.escape(name)}\s*=\s*)"{re.escape(current)}"$',
            rf'\1"{compatible}"',
            catalog,
            count=1,
        )
        if changed != 1:
            raise SystemExit(f"Could not select Android 16-compatible dependency version for {name}")
    version_catalog.write_text(catalog, encoding="utf-8")

    # Material 3 Adaptive 1.2 is the Android 16-compatible release. Use its
    # stable API name in the three UI call sites introduced in Adaptive 1.3.
    adaptive_api_files = (
        "app/src/main/java/me/magnum/melonds/ui/cheats/ui/cheatform/CheatForm.kt",
        "app/src/main/java/me/magnum/melonds/ui/dsiwaremanager/ui/DSiWareRomListDialog.kt",
        "app/src/main/java/me/magnum/melonds/ui/romdetails/ui/RomHeaderUi.kt",
    )
    for relative_path in adaptive_api_files:
        source = UPSTREAM / relative_path
        source_text = source.read_text(encoding="utf-8")
        if source_text.count("currentWindowAdaptiveInfoV2") != 2:
            raise SystemExit(f"Unexpected Adaptive API usage in {relative_path}")
        source.write_text(
            source_text.replace("currentWindowAdaptiveInfoV2", "currentWindowAdaptiveInfo"),
            encoding="utf-8",
        )

    source_overlay = ROOT / "overlay/app/src/main/java/org/syun/pokemonw2"
    source_target = UPSTREAM / "app/src/main/java/org/syun/pokemonw2"
    shutil.copytree(source_overlay, source_target, dirs_exist_ok=True)

    # Restore the real audio latency preference, disabled in the pinned core.
    def replace_once(relative_path: str, old: str, new: str) -> None:
        target = UPSTREAM / relative_path
        text = target.read_text(encoding="utf-8")
        if text.count(old) != 1:
            raise SystemExit(f"Unexpected source in {relative_path}: {old!r}")
        target.write_text(text.replace(old, new), encoding="utf-8")

    replace_once(
        "app/src/main/java/me/magnum/melonds/impl/SharedPreferencesSettingsRepository.kt",
        "audioLatency = AudioLatency.LOW,",
        "audioLatency = getAudioLatency(),",
    )
    replace_once(
        "app/src/main/res/values/feature_switches.xml",
        '<bool name="settings_audio_latency_enabled">false</bool>',
        '<bool name="settings_audio_latency_enabled">true</bool>',
    )
    replace_once(
        "app/src/main/cpp/MelonDSAudio.cpp",
        """        audioStream->setPerformanceHintEnabled(true);
        audioStream->setBufferSizeInFrames(std::min(audioStream->getBufferCapacityInFrames(), 2048));
        if (result != oboe::Result::OK) {""",
        """        if (result == oboe::Result::OK && audioStream) {
            audioStream->setPerformanceHintEnabled(true);
            audioStream->setBufferSizeInFrames(std::min(audioStream->getBufferCapacityInFrames(), 4096));
        } else {
            audioStream = nullptr;""",
    )
    # Prevent uninitialized or stale sample tails; fade shortages to silence.
    replace_once(
        "app/src/main/cpp/OboeCallback.cpp",
        """    if (num_in < len_in)
    {
        int last = num_in - 1;

        for (int i = num_in; i < len_in; i++)
            ((u32*)audioData)[i] = ((u32*)audioData)[last];
    }""",
        """    if (num_in < len)
    {
        s16* samples = static_cast<s16*>(audioData);
        const s32 left = samples[(num_in - 1) * 2];
        const s32 right = samples[(num_in - 1) * 2 + 1];
        const int fade = std::min(64, len - num_in);
        for (int i = num_in; i < len; ++i) {
            const int remain = std::max(0, fade - (i - num_in) - 1);
            samples[i * 2] = static_cast<s16>(left * remain / fade);
            samples[i * 2 + 1] = static_cast<s16>(right * remain / fade);
        }
    }""",
    )
    launcher_path = "app/src/main/java/org/syun/pokemonw2/StandaloneLauncherActivity.kt"
    # On the physical ARM64 device use the CPU recompiler; keep the software
    # renderer because the previous simultaneous OpenGL/JIT change black-screened.
    replace_once(launcher_path, '.putBoolean("enable_jit", false)',
                 '.putBoolean("enable_jit", android.os.Build.SUPPORTED_ABIS.firstOrNull() == "arm64-v8a")')
    replace_once(launcher_path, '"pokemon_standalone_compatibility_v2"', '"pokemon_standalone_compatibility_v3"')
    replace_once(
        launcher_path,
        "        applyLaunchDefaults()",
        """        applyLaunchDefaults()
        val audioPrefs = PreferenceManager.getDefaultSharedPreferences(this)
        if (!audioPrefs.getBoolean("pokemon_audio_profile_v3", false)) {
            audioPrefs.edit()
                .putString("audio_latency", "medium")
                .putString("audio_interpolation", "linear")
                .putInt("volume", 192)
                .putBoolean("pokemon_audio_profile_v3", true)
                .commit()
        }""",
    )

    rom_path = os.environ.get("POKEMON_ROM_PATH")
    if rom_path:
        rom = Path(rom_path)
        if not rom.is_file():
            raise SystemExit(f"POKEMON_ROM_PATH does not exist: {rom}")
        expected_size = 536_870_912
        original_hash = "3b3f91fe0e4cc323ea73a1d6242fa04b255d98c4e44971594624bad919713a7b"
        expected_hash = os.environ.get("POKEMON_ROM_SHA256", original_hash).lower()
        if not re.fullmatch(r"[a-f0-9]{64}", expected_hash):
            raise SystemExit("Invalid POKEMON_ROM_SHA256")
        if rom.stat().st_size != expected_size:
            raise SystemExit(f"The NDS image must be {expected_size} bytes")
        digest = hashlib.sha256()
        with rom.open("rb") as source:
            header = source.read(16)
            game_code = header[12:16]
            if header[:10] != b"POKEMON W2" or game_code not in (b"IRDO", b"IRDJ"):
                raise SystemExit("The NDS image is not supported Pokémon White 2 (IRDO/IRDJ)")
            if game_code == b"IRDJ" and "POKEMON_ROM_SHA256" not in os.environ:
                raise SystemExit("Japanese ROM requires an independently verified POKEMON_ROM_SHA256")
            source.seek(0)
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != expected_hash:
            raise SystemExit("The NDS image SHA-256 does not match the verified build input")
        if game_code == b"IRDJ":
            replace_once(launcher_path, '== "IRDO"', '== "IRDJ"')
            replace_once(launcher_path, original_hash, expected_hash)
            # Separate cache marker ensures a region change never reuses a stale ROM.
            replace_once(launcher_path, '"pokemon_w2_image_verified_v1"', '"pokemon_w2_image_verified_jp_v1"')
        elif expected_hash != original_hash:
            raise SystemExit("Only the verified original English image is supported")
        asset_target = UPSTREAM / "app/src/main/assets/bundled/pokemon_white2.nds"
        asset_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(rom, asset_target)
        print("Added user-provided game image to this private build workspace.")
    elif os.environ.get("ALLOW_MISSING_ROM") == "1":
        print("Building a source-check APK without a game image; it is not playable.")
    else:
        raise SystemExit("Set POKEMON_ROM_PATH to the private game image. The ROM is never added to this repository.")

    # Allow a ROM-free CI APK to compile and test the actual save installer.
    # Commercial ROM bytes are attached only in the owner's private packaging step.
    asset_target = UPSTREAM / "app/src/main/assets/bundled/pokemon_white2.nds"
    asset_target.parent.mkdir(parents=True, exist_ok=True)
    # A private, independently verified clear-save is optional. Never upload it
    # to this public source repository and never install an unverified seed.
    save_path = os.environ.get("POKEMON_COMPLETED_SAVE_PATH")
    if save_path:
        save = Path(save_path)
        expected_save_hash = os.environ.get("POKEMON_COMPLETED_SAVE_SHA256", "").lower()
        if not re.fullmatch(r"[0-9a-f]{64}", expected_save_hash):
            raise SystemExit("Set POKEMON_COMPLETED_SAVE_SHA256 to the verified save hash")
        if not save.is_file() or save.stat().st_size != 524_288:
            raise SystemExit("White 2 raw save must be exactly 524288 bytes")
        if hashlib.sha256(save.read_bytes()).hexdigest() != expected_save_hash:
            raise SystemExit("Completed save SHA-256 mismatch")
        shutil.copy2(save, asset_target.parent / "completed.sav")
        # The launcher has no access to the user's other apps. Use the exact
        # same app-private external directory and filename as melonDS.
        replace_once(
            launcher_path,
            "withContext(Dispatchers.IO) { ensureGameImage() }",
            "withContext(Dispatchers.IO) { ensureGameImage(); installCompletedSave() }",
        )
        replace_once(
            launcher_path,
            "    private fun hasValidHeader(file: File): Boolean = try {",
            """    private fun installCompletedSave() {
        val preferences = PreferenceManager.getDefaultSharedPreferences(this)
        val marker = "pokemon_completed_save_" + "{expected_save_hash}"
        if (preferences.getBoolean(marker, false)) return
        val externalRoot = getExternalFilesDir(null) ?: throw IOException("セーブ領域を開けません")
        val directory = File(externalRoot, "saves/clear-profile-v1")
        if (!directory.isDirectory && !directory.mkdirs()) throw IOException("セーブ領域を作成できません")
        val target = File(directory, "Pokemon White 2.sav")
        val temporary = File(directory, "completed.sav.partial")
        try {
            assets.open("bundled/completed.sav").use { input ->
                FileOutputStream(temporary).use { output ->
                    input.copyTo(output)
                    output.fd.sync()
                }
            }
            if (temporary.length() != 524288L || sha256(temporary) != "{expected_save_hash}") {
                throw IOException("セーブデータの検証に失敗しました")
            }
            if (target.isFile && sha256(target) != "{expected_save_hash}") {
                val backup = File(directory, "Pokemon White 2.pre-update-" + System.currentTimeMillis() + ".sav")
                target.copyTo(backup, overwrite = false)
                if (sha256(backup) != sha256(target)) throw IOException("セーブのバックアップに失敗しました")
            }
            // Atomic replacement in the same filesystem; do not delete the original first.
            android.system.Os.rename(temporary.absolutePath, target.absolutePath)
            if (!preferences.edit()
                .putBoolean("use_rom_dir", false)
                .putStringSet("sram_dir", setOf(android.net.Uri.fromFile(directory).toString()))
                .putString("save_state_location", "save_dir")
                .putBoolean(marker, true)
                .commit()) throw IOException("セーブ設定の保存に失敗しました")
        } finally {
            temporary.delete()
        }
    }

    private fun hasValidHeader(file: File): Boolean = try {""".replace("{expected_save_hash}", expected_save_hash),
        )



if __name__ == "__main__":
    main()
