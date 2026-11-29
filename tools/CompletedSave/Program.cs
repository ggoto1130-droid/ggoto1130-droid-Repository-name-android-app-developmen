// Offline save preparation, using a local PKHeX.Core source checkout.
// Generated shiny-locked species are intentionally non-legal for official play.
using System;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using PKHeX.Core;

// Synthetic fixture for CI only: it is not an actual playable or completed save.
if (args.Length == 2 && args[0] == "--synthetic-test-seed")
{
    if (File.Exists(args[1])) throw new IOException("Fixture already exists.");
    var fixture = new SAV5B2W2
    {
        Version = GameVersion.W2,
        Language = (int)LanguageID.Japanese,
        OT = "テスト",
        TID16 = 12345,
        SID16 = 54321,
        SecondsToFame = 1,
    };
    fixture.Misc.Badges = 255;
    File.WriteAllBytes(args[1], fixture.Write().ToArray());
    return;
}

if (args.Length != 2)
    throw new ArgumentException("Usage: completed Japanese W2 seed.sav output.sav");
string input = Path.GetFullPath(args[0]), output = Path.GetFullPath(args[1]);
if (input == output || File.Exists(output))
    throw new IOException("Choose a new output file; input is never modified.");
byte[] bytes = File.ReadAllBytes(input);
if (bytes.Length != 524288)
    throw new InvalidDataException("Expected a 512 KiB raw Gen 5 save.");
var sav = new SAV5B2W2(bytes);
if (!sav.ChecksumsValid || sav.Version != GameVersion.W2 || sav.Language != (int)LanguageID.Japanese)
    throw new InvalidDataException("Expected an intact Japanese White 2 save.");
if (sav.Misc.Badges != 255 || sav.SecondsToFame == 0)
    throw new InvalidDataException("Seed must already have all badges and a Hall of Fame record.");
// Preserve map position, party, story flags, trainer and event state of the seed.
// All original boxes are replaced; keep the seed as a separate backup.
sav.Money = 9_999_999;
sav.BoxesUnlocked = 24;
sav.Zukan.IsNationalDexUnlocked = true;
sav.Zukan.IsNationalDexMode = true;
var bag = sav.Inventory;
foreach (var pouch in bag.Pouches)
    pouch.GiveAllItems(bag, pouch.MaxCount);
bag.CopyTo(sav);

for (ushort species = 1; species <= 649; species++)
{
    var pk = new PK5
    {
        Species = species,
        Version = GameVersion.W2,
        Language = (int)LanguageID.Japanese,
        ID32 = sav.ID32,
        OriginalTrainerName = sav.OT,
        OriginalTrainerGender = sav.Gender,
        OriginalTrainerFriendship = 255,
        Form = 0,
        Ball = 4,
        MetLevel = 99,
        MetDate = new DateOnly(2013, 1, 1),
        IV_HP = 31, IV_ATK = 31, IV_DEF = 31,
        IV_SPE = 31, IV_SPA = 31, IV_SPD = 31,
        IsEgg = false,
    };
    // Construct a Gen 5 shiny PID and derive a matching gender and ability.
    // Gen 5 shininess: TID ^ SID ^ PID high ^ PID low < 8.
    uint lo = (uint)((species * 101) & 0xFFFF);
    uint hi = (uint)(sav.TID16 ^ sav.SID16 ^ lo ^ (species & 7));
    pk.PID = (hi << 16) | lo;
    byte ratio = pk.PersonalInfo.Gender;
    pk.Gender = ratio == 255 ? (byte)2 : ratio == 254 ? (byte)1 :
        ratio == 0 ? (byte)0 : (byte)((lo & 255) < ratio ? 1 : 0);
    pk.RefreshAbility(pk.PIDAbility);
    pk.Nickname = SpeciesName.GetSpeciesNameGeneration(species, pk.Language, 5);
    pk.IsNicknamed = false;
    pk.CurrentLevel = 99;
    ushort[] moves = new ushort[4];
    LearnSource5B2W2.Instance.GetLearnset(species, 0).SetEncounterMoves(99, moves);
    pk.SetMoves(moves);
    pk.HealPP();
    pk.RefreshChecksum();
    if (!pk.IsShiny || pk.IVTotal != 186 || pk.CurrentLevel != 99 || !pk.Valid)
        throw new InvalidDataException($"Generation failed for species {species}.");
    sav.SetBoxSlotAtIndex(pk, species - 1);
    sav.Zukan.GiveAll(species, true, true, LanguageID.Japanese, false);
}
for (int i = 649; i < sav.BoxCount * sav.BoxSlotCount; i++)
    sav.SetBoxSlotAtIndex(new PK5(), i);

byte[] result = sav.Write().ToArray();
var verify = new SAV5B2W2((byte[])result.Clone());
if (!verify.ChecksumsValid || verify.Money != 9_999_999 || verify.Misc.Badges != 255 ||
    !verify.Zukan.IsNationalDexUnlocked)
    throw new InvalidDataException("Save validation failed.");
for (ushort species = 1; species <= 649; species++)
{
    PKM pk = verify.GetBoxSlotAtIndex(species - 1);
    if (pk.Species != species || !pk.IsShiny || pk.IVTotal != 186 ||
        pk.CurrentLevel != 99 || !pk.Valid || !verify.GetCaught(species) || !verify.GetSeen(species))
        throw new InvalidDataException($"Round-trip validation failed for species {species}.");
}
File.WriteAllBytes(output, result);
Console.WriteLine("SHA256=" + Convert.ToHexString(SHA256.HashData(result)).ToLowerInvariant());
Console.WriteLine("649 species validated; generated save requires in-game loading and story verification.");
