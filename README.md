# valkyrie-undub — Valkyrie Profile (PS1, USA) Undub

English text with the original Japanese voices for the US PlayStation release of *Valkyrie Profile*
(SLUS-01156 / SLUS-01179). The undub also adds English subtitles for voiced lines that had no text, restores
content the US release changed or removed, and fixes sound and voice bugs of the original game.
An optional conversion puts the two discs on **one disc** with no disc swap. It is also available for the
original US discs, without the undub.

The release is a set of [xdelta3](https://github.com/jmacd/xdelta) patches applied to your own disc images.
The patches are attached to the GitHub release. This repository holds the source that generates them and no
game data.

- [Features](#features)
- [Requirements](#requirements)
- [Applying the patches](#applying-the-patches)
- [Generating the patches](#generating-the-patches)
- [Testing](#testing)
- [Playing on a PSP](#playing-on-a-psp)
- [Known limitations](#known-limitations)
- [Credits](#credits)
- [Legal](#legal)

## Features

| # | Feature | Patch |
|---|---|---|
| 1 | [Japanese voices in scenes, battles, visions and FMVs, with the scene timing to match](#1-japanese-voices) | Undub |
| 2 | [English subtitles (visions, battle lines and quips, ending FMV, Voice Collection) with an ON/OFF option, and the "Niflheim" spelling fix](#2-english-subtitles-and-text-fix) | Undub |
| 3 | [Sound and voice fixes: no cut-off or dropped lines, no silenced lines, no stalls, soft lock or music hang](#3-sound-and-voice-fixes) | Undub |
| 4 | [Content of the Japanese release restored (title logo, ending, teleport effect and more)](#4-japanese-release-content-restored) | Undub |
| 5 | [Ending credits list the Japanese cast](#5-ending-credits-with-the-japanese-cast) | Undub |
| 6 | [Mirrored dialogue portrait seam fixed](#6-mirrored-portrait-seam-fixed) | Undub |
| 7 | [Both discs on one disc, no disc swap](#7-single-disc) | Single disc (undub or original US) |

### 1. Japanese voices

- Every voice the Japanese release has a match for is replaced: 1,859 (disc 1) / 1,924 (disc 2) voice clips,
  117 clips inside mixed packs and 277 whole voice sequence packs per disc.
- Text, menus, music and sound effects stay as on the US discs. The discs keep the US game ID and size.
- The English text is the US localization from the original game, not a new translation of the Japanese script,
  so what is spoken can differ slightly from what is written.
- Scene timing follows the Japanese lines.

### 2. English subtitles and text fix

#### Spiritual Concentration visions

- The world-map visions are voiced but had no text for most lines, so in Japanese they could not be followed.
- 18 visions, 129 subtitle pages, drawn with the game's own font. Official lines come from the US script;
  lines that exist only in the visions were transcribed from the US voice clips with Whisper and corrected
  and reworded by hand.

| Before (US disc) | After (undub) |
|---|---|
| <img src="docs/images/vision_before.png" width="350" alt="Vision without subtitles"> | <img src="docs/images/vision_after.png" width="350" alt="Vision with English subtitles"> |

#### Battle lines

- Battle voice lines that have no text box get an English subtitle at the top of the battle screen, as
  "Name: line": battle start lines, Purify Weird Soul and Great Magic lines, boss lines, the lines on the
  results screen and the battle quips (spell names, taunts and call-outs).
- 1,393 lines including the quips, timed to the Japanese clips and drawn in a small font. Lines played from a
  battle's own copy of the clip are subtitled too. A line the game already shows in its own battle message
  window gets no subtitle.
- Great Magic phrases, spell names and character names follow the US English text. The other lines are
  translated as close as possible to the Japanese lines and each character's personality.

| Before (US disc) | After (undub) |
|---|---|
| <img src="docs/images/bsub_us.png" width="350" alt="Battle start without a subtitle"> | <img src="docs/images/bsub_undub.png" width="350" alt="Battle start with Lenneth's line subtitled"> |

#### Ending FMV

- The five voiced lines of the ending FMV get English subtitles, translated from the Japanese voices.
- Credits to ValkyrieSleep's [translation of the ending FMV lines](https://gamefaqs.gamespot.com/boards/199175-valkyrie-profile/81180157/989667954) on the GameFAQs Valkyrie Profile board for inspiration.

| Before (US disc) | After (undub) |
|---|---|
| <img src="docs/images/fmv_before.png" width="350" alt="Ending FMV without subtitles"> | <img src="docs/images/fmv_after.png" width="350" alt="Ending FMV with an English subtitle"> |

#### Voice Collection

- Title screen > Sound Mode > Voice Collection (unlocked by a completed save): the battle lines show at the
  bottom of the screen while a clip is previewed. Cries have no text.
- The normal magic spell names are subtitled here too (239 clips). In battle the game already shows them in its
  own spell window.

| Before (US disc) | After (undub) |
|---|---|
| <img src="docs/images/vc_us.png" width="350" alt="Voice Collection without a subtitle"> | <img src="docs/images/vc_undub.png" width="350" alt="Voice Collection with Lenneth's line subtitled"> |

#### Subtitles ON/OFF option

- A "Subtitles" row on the title screen's Configuration page and on the camp menu's Configure page
  (Left/Right; default ON). It switches the vision, ending FMV, battle and Voice Collection subtitles.
- The setting is saved to the memory card in slot 1 as its own one-block file ("VALKYRIE PROFILE OPTIONS") and
  read back at the title screen.

| Before (US disc) | After (undub) |
|---|---|
| <img src="docs/images/option_us.png" width="350" alt="Configuration page without a Subtitles row"> | <img src="docs/images/option_undub.png" width="350" alt="Configuration page with the Subtitles row"> |

#### "Niflheim" spelling

- The US script spells the realm "Nifleheim" in 20 places per disc (scenes, Lezard's battle line, Freya's
  missions and reports) and "Niflheim" in two. All 20 now read "Niflheim".

| Before (US disc) | After (undub) |
|---|---|
| <img src="docs/images/niflheim_us.png" width="350" alt="Opening narration with Nifleheim"> | <img src="docs/images/niflheim_undub.png" width="350" alt="Opening narration with Niflheim"> |

### 3. Sound and voice fixes

Bugs of the original game, most of them made more frequent or more noticeable by the longer Japanese lines.

#### Voice lines are no longer cut off or dropped

- Many Japanese lines are longer than their English counterparts. The original sound driver stops a playing
  voice stream when the next line is requested, which cuts the end of such a line.
- Sound driver patch: the next line waits until the stream has finished.
- Battle engine patch: a voice request that is refused is tried again on the next frame instead of dropped.
- One clip (disc slot 1630, Brahms's opening line in the ch. 8 Hrist battle) is resampled so it loads whole
  and can play alongside another line.

#### Battle sound effects no longer silence a voice line

- When all sound tracks are busy, a battle effect sound can take over the track of
  a voice line that has just started. Example: Arngrim's "Final Blast!" in the first Loki fight is almost
  silent.
- The battle engine now checks that its sound handle is still its own before stopping or changing a sound.

#### Voice line stalls and a soft lock

- After Gandar's Great Magic the battle sat about 40 seconds before his follow-up line and the next turn. A
  voice task that ends no longer clears the pointer to a newer task.
- A dialogue line that starts while every sound channel is busy could soft-lock the scene (e.g. after the
  ch. 8 Loki fight). The field engine now tries again on the next frame.

#### Battle-end music hang

- A race: at the end of a battle the victory music is unpacked over the battle music
  while the battle music may still be playing. If it is (a few frames late), the sound driver runs into garbage
  and the game hangs. Seen on a PSP after a Purify Weird Soul kill.
- The battle music is now stopped before the victory music is unpacked.

### 4. Japanese release content restored

Things the US release changed or removed are put back
(see [The Cutting Room Floor](https://tcrf.net/Valkyrie_Profile#Regional_Differences)).
The text stays English.

- Lezard's teleport: the Japanese effect and its sounds.

| Before (US disc) | After (undub) |
|---|---|
| <img src="docs/images/jp_teleport_us.png" width="350" alt="US teleport effect"> | <img src="docs/images/jp_teleport_undub.png" width="350" alt="Japanese teleport effect"> |

- Badrach's Purify Weird Soul: he smokes and flicks the cigarette to set off the explosion, where the US
  release has him fire his crossbow.

| Before (US disc) | After (undub) |
|---|---|
| <img src="docs/images/jp_badrach_us.png" width="350" alt="Badrach aiming his crossbow"> | <img src="docs/images/jp_badrach_undub.png" width="350" alt="Badrach smoking before the explosion"> |

- Badrach's victory pose: he lights a cigarette, where the US release has him point his crossbow.

| Before (US disc) | After (undub) |
|---|---|
| <img src="docs/images/jp_victory_us.png" width="350" alt="Badrach aiming his crossbow after the battle"> | <img src="docs/images/jp_victory_undub.png" width="350" alt="Badrach lighting a cigarette after the battle"> |

- Title screen: the logo with the ring text "Should Deny The Divine Destiny of The Destinies" and the
  katakana title.

| Before (US disc) | After (undub) |
|---|---|
| <img src="docs/images/jp_title_us.png" width="350" alt="US title logo"> | <img src="docs/images/jp_title_undub.png" width="350" alt="Japanese title logo with ring text and katakana"> |

- Ending A: the text screen before the final logo.

| Before (US disc, same moment) | After (undub) |
|---|---|
| <img src="docs/images/jp_endtext_us.png" width="350" alt="US ending goes straight to the logo"> | <img src="docs/images/jp_endtext_undub.png" width="350" alt="Restored ending text screen"> |

- Endings A and B: the ring text on the final logo.

| Before (US disc) | After (undub) |
|---|---|
| <img src="docs/images/jp_endlogo_us.png" width="350" alt="US final logo"> | <img src="docs/images/jp_endlogo_undub.png" width="350" alt="Final logo with ring text"> |

- Disc change screen: the Japanese logo behind "Please insert DISC 2".

| Before (US disc) | After (undub) |
|---|---|
| <img src="docs/images/jp_disc_us.png" width="350" alt="US disc change screen"> | <img src="docs/images/jp_disc_undub.png" width="350" alt="Disc change screen with the Japanese logo"> |

- Each restoration can be left out when building (`--no-jp-restore`, see
  [Build options](#build-options)).

### 5. Ending credits with the Japanese cast

- The staff roll at the end of disc 2 lists each character with the English **and** the Japanese voice actor
  (romanized, in the roll's own font), and adds the Japanese voice recording staff after the localization
  credits. Everything else is the US roll.
- The roll lasts as long as before, so it scrolls about 14% faster.

| Before (US disc) | After (undub) |
|---|---|
| <img src="docs/images/jp_credits_us.png" width="350" alt="US cast list"> | <img src="docs/images/jp_credits_undub.png" width="350" alt="Cast list with English and Japanese actors"> |

### 6. Mirrored portrait seam fixed

- A bug of the original game: a mirrored dialogue portrait draws some tile columns one texel short, which
  leaves vertical seams. They are faint at native resolution and clear with upscaling or HD texture packs.
- In each image: the in-game portrait on the left, and on the right its difference from the correct
  (flipped) portrait. Red inside the hair marks wrong pixels.

| Before (US disc) | After (undub) |
|---|---|
| <img src="docs/images/portrait_before.png" width="390" alt="Mirrored portrait with seam columns"> | <img src="docs/images/portrait_after.png" width="390" alt="Mirrored portrait without seams"> |

### 7. Single disc

- Most of disc 2 repeats disc 1. The single disc is disc 1 plus the 394 files only disc 2 has, under one
  file table. It is 342,403 sectors (76.09 min) and fits an 80-minute CD-R. The ending credits with the
  Japanese cast are included.
- There are two single-disc patches: one for the undub discs and one for the original US discs (English
  voices, 336,718 sectors, 74.83 min). The US one changes nothing but the disc layout and the disc swap.
- At the end of Chapter 4 the game goes straight on to Chapter 5. The "Please insert DISC 2" screen is not
  shown and nothing has to be swapped.
- Saves from the two-disc version load on the single disc, and saves made on it load on the two discs.

| Before (disc 1, end of Chapter 4) | After (single disc, same point) |
|---|---|
| <img src="docs/images/single_before.png" width="350" alt="Please insert DISC 2 prompt"> | <img src="docs/images/single_after.png" width="350" alt="Chapter 5 camp menu, no disc swap"> |

## Requirements

### Disc images

Your own dumps of all four discs, matching the [Redump](http://redump.org/) entries: one single-track `.bin`
per disc. Other formats (CHD, ECM, ISO, PBP) must be converted back first. The patches only apply to images
with exactly these checksums.

| Disc image | Size (bytes) | CRC32 | MD5 | SHA-1 |
|---|---|---|---|---|
| Valkyrie Profile (USA) (Disc 1).bin | 730448880 | `dd0422d5` | `f579cb951587081019f91af9458d305b` | `fa13cbde448a47fa87b6c7829df1c5e6215f5f66` |
| Valkyrie Profile (USA) (Disc 2).bin | 747352704 | `c2132829` | `19f36bd625e676ea5d74db612d26eb6c` | `7cc65766b46273b4ee166269170ecbaa433908fd` |
| Valkyrie Profile (Japan) (Disc 1).bin | 736700496 | `6768ae3a` | `3f81ccb4fe47b37a4105df448b6e5a79` | `463af3fc81befbbf92c89c47b16dac72fc85f30d` |
| Valkyrie Profile (Japan) (Disc 2).bin | 733675824 | `9140b9db` | `af311d15269af3d9c3d19bda7ca63e25` | `b992244720af08b97e37c1fba8dc6e86790c7fbc` |

The Japanese discs are needed because the patches take the voices from them and do not contain them.
The US single-disc patch alone needs only the two US discs.

### Tools

- xdelta3, command line (tested: 3.2.2). The patches use LZMA secondary compression; a GUI patcher whose
  xdelta3 lacks LZMA cannot read them.
- About 5 GB of free disk space while patching.

## Applying the patches

Download the `.xdelta` files from the [Releases page](../../releases). Their checksums are in
[`patches/SHA1SUMS`](patches/SHA1SUMS).

| Patch | Source | Result |
|---|---|---|
| `vpundub_disc1.xdelta` | US disc 1 + Japan disc 1, joined | Undub disc 1 |
| `vpundub_disc2.xdelta` | US disc 2 + Japan disc 2, joined | Undub disc 2 |
| `vpsingle_undub.xdelta` | Undub disc 1 + undub disc 2, joined | Undub single disc |
| `vpsingle_us.xdelta` | US disc 1 + US disc 2, joined | US single disc (English voices) |

xdelta3 takes one source file, so each patch needs two images joined into one file, in the order shown.
For the undub, follow steps 1 to 3. For the US single disc alone, only the two US discs are needed: go to
[US single disc](#us-single-disc-without-the-undub).

### Step 1: undub (discs 1 and 2)

Linux / macOS:

```sh
cat "Valkyrie Profile (USA) (Disc 1).bin" "Valkyrie Profile (Japan) (Disc 1).bin" > source1.bin
xdelta3 -d -s source1.bin vpundub_disc1.xdelta "Valkyrie Profile (USA) (Disc 1) [Undub].bin"

cat "Valkyrie Profile (USA) (Disc 2).bin" "Valkyrie Profile (Japan) (Disc 2).bin" > source2.bin
xdelta3 -d -s source2.bin vpundub_disc2.xdelta "Valkyrie Profile (USA) (Disc 2) [Undub].bin"
```

Windows (Command Prompt):

```bat
copy /b "Valkyrie Profile (USA) (Disc 1).bin" + "Valkyrie Profile (Japan) (Disc 1).bin" source1.bin
xdelta3 -d -s source1.bin vpundub_disc1.xdelta "Valkyrie Profile (USA) (Disc 1) [Undub].bin"

copy /b "Valkyrie Profile (USA) (Disc 2).bin" + "Valkyrie Profile (Japan) (Disc 2).bin" source2.bin
xdelta3 -d -s source2.bin vpundub_disc2.xdelta "Valkyrie Profile (USA) (Disc 2) [Undub].bin"
```

### Step 2 (optional): single disc

Apply this to the two undub images from step 1.

Linux / macOS:

```sh
cat "Valkyrie Profile (USA) (Disc 1) [Undub].bin" "Valkyrie Profile (USA) (Disc 2) [Undub].bin" > source3.bin
xdelta3 -d -s source3.bin vpsingle_undub.xdelta "Valkyrie Profile (USA) (Single Disc) [Undub].bin"
```

Windows (Command Prompt):

```bat
copy /b "Valkyrie Profile (USA) (Disc 1) [Undub].bin" + "Valkyrie Profile (USA) (Disc 2) [Undub].bin" source3.bin
xdelta3 -d -s source3.bin vpsingle_undub.xdelta "Valkyrie Profile (USA) (Single Disc) [Undub].bin"
```

### Step 3: check the results and add a `.cue`

| Output | Size (bytes) | CRC32 | MD5 | SHA-1 |
|---|---|---|---|---|
| Valkyrie Profile (USA) (Disc 1) [Undub].bin | 730448880 | `b17a1c51` | `7dc00b5d2ea7116f5f86e65ec3264e70` | `fe9e89771b5f76ca9ab2146d74ce6fb2ebea1686` |
| Valkyrie Profile (USA) (Disc 2) [Undub].bin | 747352704 | `cc89e1e8` | `7c007710cedaace17471c8c7e8f78456` | `53ae30822b9d1147674d351128166128293c2e24` |
| Valkyrie Profile (USA) (Single Disc) [Undub].bin | 805331856 | `7f8891c2` | `37cbd92f3f3c280fe224eb66cba2b8a9` | `5f80e1da0b2de41edcac060200076905a378b7a9` |
| Valkyrie Profile (USA) (Single Disc).bin | 791960736 | `73b76691` | `13b34906e120fab2395c00c9347387dc` | `da54b9839116ee6bc4bf610231a2785ff1e4c12d` |

Each image needs a `.cue` file next to it with the image's file name in it, e.g.
`Valkyrie Profile (USA) (Single Disc) [Undub].cue`:

```
FILE "Valkyrie Profile (USA) (Single Disc) [Undub].bin" BINARY
  TRACK 01 MODE2/2352
    INDEX 01 00:00:00
```

The `source*.bin` files can be deleted afterwards.

### US single disc (without the undub)

This patch is separate from steps 1 and 2 and applies to the original US discs. It needs no Japanese discs.

Linux / macOS:

```sh
cat "Valkyrie Profile (USA) (Disc 1).bin" "Valkyrie Profile (USA) (Disc 2).bin" > source4.bin
xdelta3 -d -s source4.bin vpsingle_us.xdelta "Valkyrie Profile (USA) (Single Disc).bin"
```

Windows (Command Prompt):

```bat
copy /b "Valkyrie Profile (USA) (Disc 1).bin" + "Valkyrie Profile (USA) (Disc 2).bin" source4.bin
xdelta3 -d -s source4.bin vpsingle_us.xdelta "Valkyrie Profile (USA) (Single Disc).bin"
```

Then check the result and add a `.cue` as in step 3.

### Notes

- xdelta3 checks the data as it patches. It stops with an error if an image is wrong or joined in the wrong order.
- One command for all steps on Linux/macOS, including the `.cue` files:
  `tools/apply_patches.sh <US disc 1.bin> <JP disc 1.bin> <US disc 2.bin> <JP disc 2.bin> [out dir]`
  (put the downloaded patches in `patches/` first, or set `PATCHES=<folder>`)
- Single disc with per-game memory cards (e.g. DuckStation): point the emulator at the card you used before,
  or copy the saves over.

## Generating the patches

### Requirements

| What | Version tested | Needed for |
|---|---|---|
| The four disc images above | Redump | everything |
| Python | 3.11 or newer (3.14) | both builders |
| numpy | 2.5 | undub builder |
| Pillow | 13 | one restoration test (`tools/battle_sprites.py`) |
| xdelta3 | 3.2.2 | writing and checking the patches |
| bash, coreutils (`cat`, `sha1sum`, `stat`) | | `tools/*.sh` |
| Free disk space | about 5 GB | `build/` |
| clang, ld.lld, llvm-objcopy, llvm-nm, llvm-objdump with the mipsel target | LLVM 23 | optional: recompiling the subtitle routines |

A different xdelta3 version can write patches with other bytes. They still apply, but will not match
`patches/SHA1SUMS`.

### Steps

1. Put the disc images here (the folders are git-ignored; symlinks work):

   ```
   roms/us/Valkyrie Profile (USA) (Disc 1)/Valkyrie Profile (USA) (Disc 1).bin + .cue
   roms/us/Valkyrie Profile (USA) (Disc 2)/Valkyrie Profile (USA) (Disc 2).bin + .cue
   roms/japan/Valkyrie Profile (Japan) (Disc 1)/Valkyrie Profile (Japan) (Disc 1).bin + .cue
   roms/japan/Valkyrie Profile (Japan) (Disc 2)/Valkyrie Profile (Japan) (Disc 2).bin + .cue
   ```

2. Run from the repository root (about 11 minutes):

   ```sh
   tools/make_patches.sh
   ```

   It writes the four images and the four patches to `build/out/` and ends with
   `OK: the generated patches match patches/SHA1SUMS`. The build is deterministic.
   After a source change, `tools/make_patches.sh --update` copies the new patches into `patches/` (git-ignored,
   for upload to a release) and rewrites `patches/SHA1SUMS`.

The script runs these steps, which also work one by one:

```sh
# undub discs and vpundub_disc{1,2}.xdelta (checks inputs, output and patch)
PYTHONPATH=src python3 -m vpundub build --disc 1 --disc 2 --out build/out

# single disc from the two undub discs, with the ending credits (archive entry 4795) of disc 2
python3 tools/extract_entry.py "build/out/Valkyrie Profile (USA) (Disc 2) [Undub].bin" 4795 build/out/entry4795.bin
python3 src/vpsingle/builder.py \
    "build/out/Valkyrie Profile (USA) (Disc 1) [Undub].bin" \
    "build/out/Valkyrie Profile (USA) (Disc 2) [Undub].bin" \
    --override 4795=build/out/entry4795.bin \
    -o "build/out/Valkyrie Profile (USA) (Single Disc) [Undub].bin"

# vpsingle_undub.xdelta (decodes it again to check)
tools/make_xdelta.sh "build/out/Valkyrie Profile (USA) (Single Disc) [Undub].bin" build/out/vpsingle_undub.xdelta \
    "build/out/Valkyrie Profile (USA) (Disc 1) [Undub].bin" "build/out/Valkyrie Profile (USA) (Disc 2) [Undub].bin"

# US single disc and vpsingle_us.xdelta: the same two commands with the original US discs
python3 src/vpsingle/builder.py \
    "roms/us/Valkyrie Profile (USA) (Disc 1)/Valkyrie Profile (USA) (Disc 1).bin" \
    "roms/us/Valkyrie Profile (USA) (Disc 2)/Valkyrie Profile (USA) (Disc 2).bin" \
    -o "build/out/Valkyrie Profile (USA) (Single Disc).bin"
tools/make_xdelta.sh "build/out/Valkyrie Profile (USA) (Single Disc).bin" build/out/vpsingle_us.xdelta \
    "roms/us/Valkyrie Profile (USA) (Disc 1)/Valkyrie Profile (USA) (Disc 1).bin" \
    "roms/us/Valkyrie Profile (USA) (Disc 2)/Valkyrie Profile (USA) (Disc 2).bin"
```

### Build options

`python3 -m vpundub build` builds everything above by default. Each addition can be left out:

| Option | Leaves out |
|---|---|
| `--no-subtitles` | vision and ending FMV subtitles and the Subtitles option |
| `--no-battle-subtitles` | battle subtitles |
| `--no-battle-quips` | the battle quip subtitles only |
| `--no-voice-collection` | Voice Collection subtitles |
| `--no-box-filter` | the check that skips a battle subtitle while the game's message window shows the line (needs LLVM) |
| `--no-camp-option` | the Subtitles row on the camp menu (the title screen row stays) |
| `--no-jp-restore [NAME ...]` | all Japanese restorations, or only the named ones |
| `--jp-restore NAME,...` | every restoration but the named ones |
| `--no-jp-credits` | the Japanese cast in the ending credits |
| `--no-text-fix` | the "Niflheim" spelling fix |

One addition is off by default:

| Option | Adds |
|---|---|
| `--turbo` | turbo: holding L2 + R2 together runs the game up to about three times as fast (not while a voice line plays) |

Restoration names (`--list-restorations`): `title-logo`, `title-katakana`, `ending-logo`, `ending-text`,
`disc-change`, `teleport`, `badrach`. A build with other options gives other checksums than the release.

### Source layout

| Path | Contents |
|---|---|
| `src/vpundub/` | undub builder: disc and archive formats, voice mapping, code patches, subtitles |
| `src/vpundub/subtitles/` | subtitle text and timing (`data/`), vision overlay (`overlay.c`), ending FMV routine (`fmvsub.S`), battle subtitles (`bsub.c`), Subtitles option (`optmenu.S`, `campmenu.S`), compiled routines |
| `src/vpundub/subtitles/vcsub.*` | Voice Collection subtitles |
| `src/vpundub/restore.py` | Japanese release restorations |
| `src/vpundub/textfix.py` | "Niflheim" spelling fix |
| `src/vpundub/credits/` | ending credits with the Japanese cast |
| `src/vpundub/turbo/` | turbo (`--turbo`) |
| `src/vpundub/asm/` | portrait seam (`portrait_tile.s`), sound handle (`se_handle_check.s`), voice task owner (`voice_owner_check.s`), field voice retry (`field_voice_retry.s`), battle-end music (`battle_music_stop.s`) |
| `src/vpsingle/` | single-disc builder and its code patches |
| `tools/extract_entry.py` | copies one archive entry out of a disc (the credits for the single disc) |
| `tools/psp_config.py` | sets values in a PSP EBOOT's POPS config |
| `tools/make_patches.sh` | builds everything and checks the patches |
| `tools/make_xdelta.sh` | writes and checks one joined-source patch |
| `tools/apply_patches.sh` | applies the release patches |
| `tools/subtitle_overlay.py` | recompiles the subtitle and menu routines (`--check` compares them with the sources) |
| `tools/turbo_stub.py` | recompiles the turbo routine |
| `tools/battle_sprites.py`, `tools/timview.py` | battle sprite sheet reader (used by the restoration tests) |
| `tools/import_bsub.py` | imports the battle subtitle text from the subtitle project (not needed for a build) |
| `tests/` | unit tests |
| `patches/SHA1SUMS` | checksums of the release patches (the patches are attached to the GitHub release) |

More detail: [DESIGN.md](DESIGN.md), [TECHNICAL.md](TECHNICAL.md).

## Testing

```sh
PYTHONPATH=src python3 -m unittest discover -s tests
```

- Standard library `unittest` only. Tests that need the disc images skip without `roms/`.
- With the images the full run takes about 25 minutes, since it rebuilds the discs.

In-game checks (on this or earlier builds of the release):

| Check | Emulator | Result |
|---|---|---|
| Undub, full game replay from input movies: Hard 100% with A ending and Seraphic Gate (376 segments), B and C endings (99), prologue (24) | BizHawk 2.11.1 | no hang or freeze |
| Undub, battle and scene play tests: every Purify Weird Soul and Great Magic, Badrach's victory pose and more (127 tests) | BizHawk 2.11.1 | 127 pass |
| Ending credits with the Japanese cast: whole roll, "Fin" and epilogue | BizHawk 2.11.1 | pass |
| "Niflheim" text: opening and ending narration, Freya, Arkdain, Lezard's battle line | BizHawk 2.11.1 | pass |
| Ending FMV, all five subtitle lines | BizHawk 2.11.1 | pass |
| Voice Collection subtitles | DuckStation | pass |
| Voice Collection spell names: Jelanda's Fire Lance, Fire Storm, Icicle Edge | BizHawk 2.11.1 | pass |
| Undub as an EBOOT, with the POPS config setting | PSP | Purify Weird Soul kill, camp menu, Yumei scene pass |
| US single disc, full game replay (376 segments) | BizHawk 2.11.1 | no segment worse than on the two discs |
| Single disc, Chapter 4 to 5 from a memory card | BizHawk, Beetle PSX, SwanStation, DuckStation | pass |
| Single disc, visions, ending FMV, battle subtitles, restored title and ending A | BizHawk 2.11.1 | pass |
| Save made on the single disc continues on original disc 2 | BizHawk 2.11.1 | pass |

## Playing on a PSP

The undub discs work on a PSP's PS1 emulator as an EBOOT made from both `.cue` files.
Testing on a PSP was limited: a PSP-1000 running the ARK-5 custom firmware, with the EBOOT made by
[pop-fe](https://github.com/sahlberg/pop-fe). Other PS1-to-EBOOT tools were not tested.

- Set Disc Load Speed to Normal (HOME → Settings). With Fast the ending FMV plays too fast.
- If no subtitles show at all, the Subtitles option is OFF on the memory card. Turn it ON on the title
  screen's Configuration page.
- POPS can hang when a Purify Weird Soul kills the last enemy (with the original US discs too). One setting in
  the EBOOT's POPS config prevents it:
  `python3 tools/psp_config.py EBOOT.PBP --inplace --set 0x0c=7 --set 0x90=7`
- The undub's battle-end music fix (see [Sound and voice fixes](#3-sound-and-voice-fixes)) removes one cause
  of that hang, but on a PSP the POPS setting is still needed.

## Known limitations

- About 150 Japanese clips per disc are longer than the engine can load whole and are streamed. If another
  voice line starts while one of them plays, that line waits for the stream to end.
- Flipped background tiles (some dungeon pillars, ice cave crystals, a town sky) lose one texel as the
  portraits did. This is invisible at native resolution and can show as a thin seam with upscaling.
- Emulator savestates made on the US discs do not work on the patched discs. Use memory-card saves.

## Credits

- mugi, for the original Valkyrie Profile undub. It was used as a reference only; no data or code is reused.
- [psx-spx](https://psx-spx.consoledev.net/) (Martin Korth and maintainers) for the PlayStation hardware documentation.
- Neill Corlett's ECM tools as the reference for the sector EDC/ECC algorithm (reimplemented, no code copied).
- [xdelta3](https://github.com/jmacd/xdelta) by Joshua MacDonald.
- BizHawk, Mednafen / Beetle PSX, SwanStation, DuckStation and gamescope, used for testing.
- [The Cutting Room Floor](https://tcrf.net/Valkyrie_Profile#Regional_Differences) for the list of regional differences.
- ValkyrieSleep's [translation of the ending FMV lines](https://gamefaqs.gamespot.com/boards/199175-valkyrie-profile/81180157/989667954) on the GameFAQs Valkyrie Profile board for inspiration.
- The_Ho on GBAtemp ([POPS config research](https://gbatemp.net/threads/pops-on-psp-vita-config-research.607286/page-5#post-9759481)) for the PSP EBOOT config setting.
- Cloudstrife7894 and the other users who gave suggestions in the project's [RetroGameTalk thread](https://retrogametalk.com/threads/valkyrie-profile-ps1-undub.74982/).
- [MobyGames](https://www.mobygames.com/) and [IMDb](https://www.imdb.com/) for the romanized names of the Japanese cast.
- Vision-only and battle lines without US text were transcribed with faster-whisper and the Whisper large-v3
  model, then corrected and reworded by hand.

## Legal

The project's own code, scripts and documentation are under the [MIT licence](LICENSE). The licence does not
cover the game or anything taken from it.

*Valkyrie Profile* © 1999 tri-Ace / Enix (now Square Enix). This is an unofficial fan project. The repository
contains no disc images. You need your own copies of all four discs. The patches hold the project's own
changes, the subtitle modules (with glyphs rendered from the disc font), a small subtitle font, the rebuilt
credits roll (glyphs cut from the US roll) and one resampled voice clip per disc (about 34 KB).
