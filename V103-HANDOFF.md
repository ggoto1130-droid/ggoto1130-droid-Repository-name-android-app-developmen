# v1.0.3 private release handoff

Status: source changes only. No new signed APK or completed save has been generated or tested. The previous release's English cartridge is IRDO; Japanese is IRDJ. The user waived Japanese language conversion. Use the original English cartridge extracted from their v1.0.2 APK. Do not put ROM, saves or signing keys in this public repository.

## Save preparation
Use an already completed, English White 2 raw 524288-byte save. A Hall of Fame timestamp and eight badges are minimum checks, not proof that every post-game event is done. Confirm the remaining story events in-game first. Use a local checkout of PKHeX at 4d7d8c73fb18dbb01d1bc039ab7ac5956fe15b0d and .NET 10:
```sh
dotnet run --project tools/CompletedSave -c Release -p:PKHeXSource=/absolute/path/to/PKHeX -- /private/clear-seed.sav /private/completed.sav
```
This preserves the seed's progress/party and replaces PC boxes with 649 generated species; save checksum and boxed species are checked by reloading. Generated Pokémon can be non-legal, including shiny-locked species; offline use only. The output must be opened and tested in-game before release.

## APK
Set the following environment variables in a private build environment (values omitted):
- POKEMON_ROM_PATH and POKEMON_ROM_SHA256 (original English IRDO)
- POKEMON_COMPLETED_SAVE_PATH and POKEMON_COMPLETED_SAVE_SHA256
- POKEMON_KEYSTORE, POKEMON_KEYSTORE_PASSWORD, POKEMON_KEY_ALIAS and POKEMON_KEY_PASSWORD (the existing release key)

Run scripts/build-android.sh. Verify package org.syun.pokemonw2.standalone, versionCode 4, versionName 1.0.3, signer certificate equality with v1.0.2, ZIP/DEX/native libraries, ROM and save hash. The launcher seeds the completed save once and backs up the prior default save before atomic replacement. Existing save-state snapshots may conflict with a new completed save; verify before restoring them. Test cold start, audio, save/load, boxes, story, and upgrade on a physical Pixel 8. Do not publish or describe a source-check APK without the private ROM and save as a playable release.
