# Technical notes

## Images

| Image | Sectors | SHA-1 |
|---|---|---|
| US disc 1 (SLUS-01156) | 310,565 | `fa13cbde448a47fa87b6c7829df1c5e6215f5f66` |
| US disc 2 (SLUS-01179) | 317,752 | `7cc65766b46273b4ee166269170ecbaa433908fd` |
| Japan disc 1 | 313,223 | `463af3fc81befbbf92c89c47b16dac72fc85f30d` |
| Japan disc 2 | 311,937 | `b992244720af08b97e37c1fba8dc6e86790c7fbc` |
| Undub disc 1 | 310,565 | `fe9e89771b5f76ca9ab2146d74ce6fb2ebea1686` |
| Undub disc 2 | 317,752 | `53ae30822b9d1147674d351128166128293c2e24` |
| Undub single disc | 342,403 | `5f80e1da0b2de41edcac060200076905a378b7a9` |
| US single disc | 336,718 | `da54b9839116ee6bc4bf610231a2785ff1e4c12d` |

All are single-track MODE2/2352 images.

## Patches

| Patch | Bytes | SHA-1 | Joined source SHA-1 |
|---|---|---|---|
| `vpundub_disc1.xdelta` | 1,114,166 | `6f6e00aa5b1610d719f965aa5d08112883d96f04` | US 1 + JP 1 |
| `vpundub_disc2.xdelta` | 1,271,361 | `e9e3ebd2afd784970f12be1b06938e813097d2e9` | US 2 + JP 2 |
| `vpsingle_undub.xdelta` | 360,568 | `9da5cfb8aa5c971546b4139b93335d1cc605dfe1` | `08a1a4c5496af9900d848cc7655eb10ab426b1da` |
| `vpsingle_us.xdelta` | 328,588 | `984cc38288ff136256e317201215016e2f795f26` | `2e92ed8f77c198c6769ed3b2175f90f83185e740` |

- Encoder options, undub: `xdelta3 -e -9 -A -B <joined size>` (LZMA secondary compression by default).
- Encoder options, single disc: `xdelta3 -e -9 -S djw -A -B 1610612736`.
- `-B` makes the source window cover the whole joined file; the 64 MiB default would not reach the second
  image. `-A` drops the application header, which would hold file names. Decoding needs no options.
- Made with xdelta3 3.2.2.

## What the undub changes (relative to the US discs)

| | Disc 1 | Disc 2 |
|---|---|---|
| Voice sound objects replaced | 1,859 | 1,924 |
| Sound items replaced inside mixed packs | 117 | 117 |
| Voice sequence packs replaced whole | 277 | 277 |
| Kept US (no JP match / battle banks) | 10 / 5 | 6 / 5 |
| Archive growth | +8.52 MB | +9.68 MB |

- Game data lives in `VALKYRIE.BIN`: an encrypted file table (XOR keystream) over about 5,000 slots, most of
  them SLZ-compressed. Voices are archive data (SPU-ADPCM sound objects and sequence packs), not XA or STR.
- Timing (`mapping/scenefix.py`): two waits in scene overlay 1988 and the line holds of final-battle overlay
  1810 take the JP values.
- Sound driver (boot executable): a running voice stream is no longer stopped by the next upload; the next
  line waits.
- Battle engine (slot 1490): a refused voice request is retried on the next frame.
- Scene overlay 1988: Lezard's opening box in the ch. 8 fight (msg `0x89A`) waits 200 frames instead of 60.
  A box stays up for its typing time plus its waits and never waits for the voice; the JP release types about
  four times slower, which is what keeps its boxes up for the whole line.
- Slot 1630 (Brahms's opening line in the ch. 8 Hrist battle): the JP clip is resampled by 5 semitones to
  15 sectors so it is uploaded whole instead of streamed. Clips of 16 or more sectors are streamed by the engine.
- Portrait seam (field engine, slot 2292, renderer `0x8004e334`, `asm/portrait_tile.s`): mirrored portraits
  drew sheet-column-0 tiles as 15 texels over 16 pixels.
- Vision subtitles (world-map module, slot 4796): a C overlay (`subtitles/overlay.c`) draws the cues in
  `subtitles/data/disc{1,2}.json` with the disc font. Official lines are references into the US script
  (slot, offset, word range), not text. Both discs get the same 129 pages for 18 visions; each page is timed
  against the JP clip it accompanies.
- Ending FMV subtitles (FMV player pack 4616): a hand-written MIPS routine (`subtitles/fmvsub.S`) in the spare
  bytes of the slot draws the five voiced lines, translated from the JP voices (inspired by ValkyrieSleep's
  translation on the GameFAQs board). The routine and its data must fit 0x400 bytes of free RAM after the player
  (`RAM_ROOM`); the slot grows from 151 to 152 sectors.

### Battle subtitles (`subtitles/battle.py`, `bsub.c`, `snapfont.py`)

- Voice lines with no text box get "Name: line" at the top of the battle screen: up to 2 centred lines of
  288 px, light grey text with a light yellow name, faded in and out.
- 1,393 lines (the same on both discs) and 59 glyphs, including the battle quips (single clips of slots 9-1020
  loaded per attack: spell names, taunts, boss call-outs; `--no-battle-quips`). The font is the game's 12-row font
  reduced to 8 rows without filtering; a few glyphs are drawn by hand.
- Lines played from a battle pack's own copy of a clip (33 slots per disc, e.g. Bloodbane) get their record in the
  spare bytes of that pack item; a clip with no room is trimmed by its silent tail blocks.
- Each line is timed from the JP clip's ADPCM length and pitch. No subtitle is drawn while the game shows the
  same line in its battle message window.
- The runtime sits in dead functions of the boot executable; its state is in unused stack room at
  `0x801FE100`. The battle engine (slot 1490) is re-encoded whole and must fit the original 97 sectors.

### Voice Collection subtitles (`subtitles/vcsub.c`, `vcsub.py`)

- Title overlay (slot 1), Sound Mode > Voice Collection: the clip table (1,239 single-clip slots in menu order)
  plays each clip with the same driver call as the battle. A routine hooked there looks the slot up in the
  battle subtitle table and draws the line at the bottom of the screen on a dark box, in the battle subtitle
  font, faded in and out, without the speaker's name (the menu shows it).
- 1,056 lines (817 battle lines and 239 spell names), 59 glyphs, 41,213 bytes of text; 2,952 bytes of code.
  Slot 1 grows from 120,832 to 147,122 bytes.
- The code is committed compiled (`vcsub_rt.json`); the build fills in the text and glyph tables.
- The 239 normal magic spell name clips are Voice Collection only (`battle.json` `"_vc_only"`): in battle the game
  shows its own spell window for them, so the battle slots, boot executable and battle runtime are unchanged by
  them.

### "Niflheim" text fix (`textfix.py`, `--no-text-fix`)

- The US script spells "Nifleheim" 20 times per disc (byte-identical on both discs): scene scripts 3634, 3664 (x3),
  3976, 4597, 4722, the battle message table 1988 item 2 and 12 strings in the Valhalla/Freya text (slot 4807, own
  glyph table). The game already has "Niflheim" twice (4256, 4807).
- Every string keeps its length: the letter is dropped and the rest moves left (a 0 or a space fills the end).
  SLZ blocks are re-encoded; pack items after a changed one move down and stay 4-byte aligned; slots keep their
  size. The build checks that no "Nifleheim" is left.

### Subtitles option (`subtitles/options.py`, `optmenu.S`, `campmenu.S`)

- Flag: a 4-byte options block at `0x800236C0` in dead libgpu code of the executable; the byte at `0x800236C2`
  is read by the vision overlay, the FMV routine, the battle subtitles and the Voice Collection.
- Title Configuration screen (slot 1): a "Subtitles" row under Window bright. Default sets ON.
- Camp menu Configure page (slot 2184): the same row.
- Memory card: `bu00:BASLUSP01156VPOPT`, one block, read at the title screen and written when the value
  changes.

### Japanese release restorations (`restore.py`, `relink.py`)

| Name | What | US slot | How |
|---|---|---|---|
| `title-logo` | ring text on the title logo | 6 item 2 | JP item |
| `title-katakana` | katakana title under the logo | 1 | the image is still on the US disc; a 48-instruction routine adds the sprite the US code dropped |
| `ending-logo` | ring text on the final logo of endings A and B | 4723 items 0, 2 | JP tile sheet and layout |
| `ending-text` | ending A text screen before the logo | 4723 item 3 | scene script rebuilt |
| `badrach` | Purify Weird Soul ends with the cigarette; victory pose lights a cigarette | 1521, 2013 | JP code relinked, JP animation table and sprites; victory sprites: whole JP slot 2136 |
| `teleport` | Lezard's teleport effect and sounds | 3692, 3694, 3696, 3897, 3898, 3900, 3915, 3918, 3921, 4727 | JP routine relinked over the US one |
| `disc-change` | pictures behind "Please insert DISC 2" | 4767-4793 | whole JP slots; the English text is drawn by the US code |

### Stale sound handle (`codepatch.py`, `asm/se_handle_check.s`)

- Original-game bug, also on the US discs. The battle engine task at `0x80056AE0` (slot 1490) plays two
  looping effect sounds, keeps their track numbers, fades them every frame and then stops them. It never
  checks that a track still holds its sound.
- When all 8 driver tracks are busy, the allocator hands such a track to a new voice clip, and the task fades
  and stops that clip. Seen with Arngrim's "Final Blast!" in the first Loki fight.
- Fix: the volume and stop calls run only while the track is on and still holds the task's sound id.

### Voice task owner (`codepatch.py`, `asm/voice_owner_check.s`)

- Original-game race, exposed by the longer JP lines. A battle voice task clears its character's task pointer
  (+0x14) when it ends, without checking that the pointer is still its own.
- Gandar's JP Great Magic chant (about 680 frames, US 418) ends 6 frames after his follow-up line has started,
  so it clears the pointer to the new task. The turn code then never finds the task and waits for both lines'
  full 999-frame timeout: about 40 s on the battle screen.
- Fix: 18 words at `0x80052DC0` (slot 1490) rewritten in place to check `owner->+0x14 == this task` before the
  clear.

### Field voice start retry (`codepatch.py`, `asm/field_voice_retry.s`)

- Original-game bug, on both US discs. The dialogue window task (field engine, slot 2292) starts a window's
  voice once. When no SPU voice is free the driver answers -1, which is stored as channel 255; the window then
  waits on a channel that never ends (soft lock, seen after the ch. 8 Loki fight).
- Fix: a refused start leaves the request pending, so it is tried again on the next frame.

### Battle-end music (`codepatch.py`, `asm/battle_music_stop.s`)

- At the end of a battle (slot 1490) the game fades the battle music out and then unpacks the victory music
  over the music buffer. It never stops the battle music and relies on the fade having ended first, which it
  does by only 3-4 frames.
- When the overwrite comes first, a channel reads the new data as an order list, jumps into the stack and runs
  zero-delay commands forever inside the timer interrupt: the game hangs. Any difference in interrupt timing
  can cause it, which fits the intermittent hang on the PSP after a Purify Weird Soul kill.
- Fix: 46 words over that step (`0x8006C0DC-0x8006C193`): the same wait, then all channels off the way the
  game's start-music routine does it, then the original upload and unpacking.

### Ending credits with the Japanese cast (`credits/`)

- Disc 2 slot 4795 (read by overlay 4794): a pack of picture strips (4-bit, 16 / 20 / 24 px tables) and a
  script of strip indices and layout codes.
- Each cast group becomes one entry with one line per character: the role (cut from the US group strip), the
  English actor (US strip) and the Japanese actor, romanized and drawn from glyphs cut from the US 24 px strips.
  A "Japanese Voice Recording" block follows the localization credits.
- The roll always lasts 18,000 frames, so it scrolls about 14% faster.
- The pack is read whole into the heap and each strip copied into its own block: measured from a save at the
  end of the game, the new pack leaves the heap with room to spare. The VRAM strip cache is simulated by the
  build (`credits/vram.py`), which fails on a stale draw.
- Disc 1 keeps the US slot 4795 (it is never shown there).

### Turbo (`turbo/`, build option `--turbo`, off in the release)

- A 192-byte routine in a dead function of the boot executable (`0x80014B8C`), hooked into the wait loop of
  `VSync` at `0x8001FE1C`.
- It reads the pad buffer: status ok, a digital pad or a DualShock, and L2 and R2 both down. Otherwise the
  original branch runs.
- While held, the wait ends after a third of the normal scanline count (root counter 1). Nothing is skipped,
  so the speed-up is limited by how fast the game produces frames. The SPU is not affected.
- No speed-up while a voice clip plays: timed battle scenes hold each box for a fixed number of frames, and
  sped up the box could end before its voice and stop the scene.

### PSP's PS1 emulator

| Rule the build follows | Reason |
|---|---|
| Nothing in the BIOS kernel area `0x8000A000-0x8000DFFF` | code run there hangs at the first voice |
| No boot stub and no copying at boot | dead code on the disc is used instead |
| Runtime state outside code pages | the emulator recompiles code |
| State not at `0x801FE000-0x801FE09A` | one song overruns the music buffer up to there |

- POPS can hang when a Purify Weird Soul kills the last enemy, with the original US discs too. Setting
  `0x0C` and `0x90` of the EBOOT's POPS config to 7 (taken from another game's config, per The_Ho's POPS config
  research on GBAtemp) prevents it:
  `tools/psp_config.py EBOOT.PBP --inplace --set 0x0c=7 --set 0x90=7`.

## What the single disc changes

- 394 files (about 39.7k sectors) exist only on disc 2. They are appended after disc 1's data, over the
  end-of-archive padding.
- File table: 5,120 entries (BCD MSF + size), keystream seed `0x64283921`, rebuilt to list every file of both
  discs. Entries 2 and 3 are the disc 1 and disc 2 markers; the single disc has both.
- `lid_wait` (boot executable, function `0x80011F3C`): the disc-change routine waited for the lid to open and
  close. It now lets the pending Stop finish and issues Standby until accepted, so the drive spins up again
  with no lid cycle. Note the R3000 load delay: `lw ra` must not directly precede `jr ra`.
- `prompt_blank` (archive entries 1, 2174, 4806): the three overlays that hold the disc-change routine turn
  the display on for the prompt with `SetDispMask(1)`; the argument becomes 0, so the screen stays blank for
  the roughly 2 s of spin-up. `slz.py` rewrites only the tokens covering that word; the entries keep their
  sector counts.
- Credits: entry 4795 differs between the undub discs (disc 2 has the Japanese cast). The builder takes it from
  disc 2 (`--override 4795=<file>`, file from `tools/extract_entry.py`).
- Saves: the game names saves with disc 1's serial on both discs and stores no disc positions, so saves move
  freely between the two-disc and single-disc versions.

## References

- The_Ho, POPS config research (GBAtemp),
  <https://gbatemp.net/threads/pops-on-psp-vita-config-research.607286/page-5#post-9759481>: the PSP EBOOT config
  setting.
- MobyGames and IMDb: romanized names of the Japanese cast.
- The Cutting Room Floor, <https://tcrf.net/Valkyrie_Profile#Regional_Differences>: the regional
  differences behind the restorations.
- psx-spx, <https://psx-spx.consoledev.net/>: CD-ROM sector format, SPU and SPU-ADPCM, GPU packets, PS-X EXE.
- ECMA-130 Annex A/B (EDC/ECC), ECMA-119 (ISO 9660) with the CD-XA fields, RFC 3284 (VCDIFF).
- Neill Corlett's ECM tools: structure of the EDC/ECC algorithm (reimplemented, no code copied).
- The `VALKYRIE.BIN` formats, sound driver, battle and field engines, credits roll and the disc-change routine were
  reverse-engineered for this project from the US and JP discs.

## Attributions

- mugi: the original Valkyrie Profile undub, used as a reference only.
- Cloudstrife7894 and the other users of the project's RetroGameTalk thread, <https://retrogametalk.com/threads/valkyrie-profile-ps1-undub.74982/>: suggestions.
- xdelta3 (Joshua MacDonald, Apache-2.0): patch format and tool.
- BizHawk (Nymashock / Mednafen PSX), Beetle PSX, SwanStation, DuckStation, gamescope: testing.
- faster-whisper (SYSTRAN) and Whisper large-v3 (OpenAI): first transcription of vision-only and battle lines,
  corrected by hand.
- *Valkyrie Profile* © 1999 tri-Ace / Enix (now Square Enix).
