# Design

## Layout

| Path | Purpose |
|---|---|
| `src/vpundub/` | undub builder (Python package, run as `python3 -m vpundub`) |
| `src/vpsingle/` | single-disc builder (plain scripts, run as `python3 src/vpsingle/builder.py`) |
| `tools/` | patch generation, patch application, compilers for the subtitle, menu and turbo routines |
| `tests/` | `unittest` tests; `test_single_*.py` cover `src/vpsingle` |
| `patches/` | `SHA1SUMS` of the release patches; the `.xdelta` files are release assets (git-ignored here) |
| `docs/images/` | README screenshots |
| `roms/`, `build/` | your disc images and generated output (git-ignored) |

## Pipeline

```
US disc N + JP disc N ──vpundub──> undub disc N ──┐           (vpundub_discN.xdelta)
                                                  ├─vpsingle─> undub single disc   (vpsingle_undub.xdelta)
US disc M + JP disc M ──vpundub──> undub disc M ──┘

US disc 1 + US disc 2 ─────────────────vpsingle─> US single disc      (vpsingle_us.xdelta)
```

Each patch uses two images joined into one xdelta3 source, so data taken from either image is a copy
instruction and the patch carries almost no game data.

## Undub builder (`src/vpundub`)

| Module | Role |
|---|---|
| `disc/` | raw 2352-byte sectors, EDC/ECC, ISO 9660, image read/rebuild/verify |
| `archive/` | `VALKYRIE.BIN`: encrypted file table (`toc.py`), SLZ compression (`slz.py`) |
| `assets/` | voice sound objects, SPU-ADPCM, clip resampling (`clipfit.py`) |
| `mapping/voicemap.py` | which US voice slot takes which JP data |
| `mapping/scenefix.py` | data-only scene timing patches (JP values) |
| `codepatch.py`, `asm/` | sound driver, battle engine (voice retry, sound handle, voice task owner, battle-end music), field engine (voice start retry) and portrait renderer patches |
| `subtitles/` | vision subtitle overlay, ending FMV subtitle routine, battle subtitles (`battle.py`, `bsub.*`, `snapfont.py`), Voice Collection subtitles (`vcsub.*`), Subtitles option (`options.py`, `optmenu.S`, `campmenu.S`), placement of the added code (`layout.py`, `slzopt.py`) |
| `restore.py`, `relink.py` | Japanese release restorations; `relink.py` moves a JP routine to its US address |
| `textfix.py` | English text fix ("Nifleheim" -> "Niflheim"), same-length string edits |
| `credits/` | ending credits with the Japanese cast: strip pack, script, layout, glyphs, VRAM cache check |
| `turbo/` | turbo routine and its hook in the frame wait (`--turbo`) |
| `build.py` | the build: verify inputs, plan, replace, rebuild, verify output, write patch |

Design choices:

- Inputs are checked against the Redump SHA-1s; the output is verified sector by sector and slot by slot.
- A replacement keeps the slot's kind, line, group and sample layout; anything unmatched stays US.
- Code and timing patches name their original bytes and refuse to apply to anything else.
- Compiled routines (`overlay.bin`, `fmvsub.bin`, `bsub_rt.bin`, `vcsub_rt.json`, `optmenu_rt.json`, the turbo
  stub) are committed, so a build needs no compiler. Tests recompile them when LLVM is present and compare.
- Every addition is on by default and has a `--no-…` build option to leave it out (see README "Build
  options"), and each restoration has its own name. Turbo is the exception: it changes the game's pace, so it
  is off unless `--turbo` is given.
- Added code lives in dead functions of the boot executable and in spare room of the slots it belongs to.
  Nothing is placed in the BIOS kernel area and nothing is copied at boot, and runtime state is kept out of
  code pages. The PSP's PS1 emulator needs these rules.
- A patched code slot may not need more sectors than the original; the build refuses it otherwise.
- One flag in the executable switches all subtitles. The Subtitles menu rows change it and store it in a
  separate one-block memory-card file, so game saves keep the US format.
- Both discs carry the same subtitle module, so the single-disc merge needs no special case. The credits roll
  is the one slot that differs; the single-disc build takes disc 2's copy with `--override`.
- The build is deterministic. xdelta3 runs with `-A`, so no file names end up in the patch.

## Single-disc builder (`src/vpsingle`)

| Module | Role |
|---|---|
| `vptoc.py` | archive file table codec |
| `cdsector.py` | Mode 2 Form 1 sector encoding |
| `file_diff.py` | file-level comparison of disc 2 against disc 1 |
| `slz.py` | token-level edit of SLZ-compressed overlays |
| `patches.py` | `lid_wait` (boot executable) and `prompt_blank` (three overlays) |
| `builder.py` | merge: disc 1 + disc-2-only files, unified file table, patches; `--override N=file` replaces one entry |

Design choices:

- Disc 1 stays in place; the 394 disc-2-only files go over disc 1's end-of-archive padding.
- One file table lists every file of both discs and carries both disc markers, so the game's own
  disc check passes for either disc.
- Only the lid wait of the disc-change routine is replaced; the rest of the routine runs as before.
- The builder stops if a shared file differs between the two input discs.
