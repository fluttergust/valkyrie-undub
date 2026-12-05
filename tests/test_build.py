"""Phase 5 tests: end-to-end build, determinism and output verification.

    PYTHONPATH=src python3 -m unittest tests.test_build -v
"""
from __future__ import annotations

import shutil
import tempfile
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from test_disc import need, sha1_file  # noqa: E402
from vpundub.build import BuildError, build_disc, verify_output  # noqa: E402
from vpundub.disc.image import DiscImage  # noqa: E402

# Expected output of `python -m vpundub build --disc N` (regression: any change
# to the build must be deliberate and update these values).
EXPECTED_SHA1 = {      # release default: every JP restoration, the battle subtitles (static layout, message-window filter), the title and camp Subtitles rows, no turbo since 2026-12-01 (before: the L2 + R2 turbo, 2026-11-24, --no-turbo then 592f4548… / 74734b4a…; before the vpsub ports 5369471d… / 35467820…)
    1: "fe9e89771b5f76ca9ab2146d74ce6fb2ebea1686",   # vpsub df48dcf: 239 normal magic spell names Voice Collection only (2026-12-04; before 99cba26e…); vpsub 6a6b0d0: 1627/2801 skipped (2026-12-04; before 8af257a7…); "Niflheim" text fix (2026-12-04; before b272d5e2…);  ending FMV lines from ValkyrieSleep's translation, 5 cues, pack 4616 151 -> 152 sectors (vpsub 17ba0f2, 2026-12-02; before d3fc8826…); records for lines played from battle packs' own copies (vpsub 2bff4b3, 2026-12-01; before 0921209f…, 2094/300b speaker Loki; before 8ed47b79…); turbo off by default (2026-12-01, user); with --turbo f676c5aa… (vpsub 7211b5a battle text; before f1a3f94f…, bde568a0…)
    2: "53ae30822b9d1147674d351128166128293c2e24",   # vpsub df48dcf (before 49426e8a…); vpsub 6a6b0d0 (before 0b2211f3…); "Niflheim" text fix (2026-12-04; before e73e0952…);  ending FMV text (vpsub 17ba0f2; before b211d767…); pack copies (vpsub 2bff4b3; before 8971c6a0…, Loki; before 55a4edf1…); JP cast in the ending credits (2026-12-01; 8625ad61… had the stale Iseria strip; before 31de8cd9…); not built by a test
}
NO_CAMP_SHA1 = {       # --no-camp-option
    1: "112cce1efd46125976711a0feb1f0e0facf82dba",
}
NO_BOX_SHA1 = {        # --no-box-filter (bsub.c compiled at build time)
    1: "e8725970c8594da851e8f3aa96a412f171acff84",
}
NO_BATTLE_SHA1 = {     # --no-battle-subtitles
    1: "baed6b9cb6222a0e12e793694fc32b338c2ad7c0",
    2: "18eb7968978abc8d71df7a4827083221f557ef26",
}
NO_JP_SHA1 = {         # --no-jp-restore --no-battle-subtitles
    1: "5df948871dc0af6817f913037fff91038c1b8c40",   # "Niflheim" text fix (2026-12-04; before 3943cbe2…);  ending FMV text (vpsub 17ba0f2; before ee65344b…); Lezard text box wait 0x89A only (2026-12-01; was 10dd9710… with 0x8B3, before bb5bdec8…) (unchanged by vpsub 7211b5a)
    2: "89682899b4905712a60712641a86d65e7950fd1d",   # not checked by a test (from before the Lezard waits)
}
# The variants below the default still hold older values (from before FIELD_VOICE_PATCHES, the battle music fix
# and the quips; no unit test builds them); update them from the next full rebuild.
TMP = ROOT / "build" / "test_build"


class TestBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TMP.parent.mkdir(parents=True, exist_ok=True)
        cls.tmp = Path(tempfile.mkdtemp(dir=TMP.parent, prefix=f".{TMP.name}_"))   # own folder per run

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @need("us1")
    @need("jp1")
    def test_disc1_deterministic_and_verified(self):
        res = build_disc(1, out_dir=self.tmp, patch=False, log=lambda m: None)
        self.assertEqual(sha1_file(res.bin_path), EXPECTED_SHA1[1])
        self.assertEqual(res.manifest["output"]["sectors"], 310565)
        self.assertGreater(res.manifest["filler_tail_sectors_left"], 0)
        self.assertGreater(res.manifest["subtitles"]["pages"], 50)
        self.assertEqual(res.manifest["subtitles"]["battle"]["lines"], 1393)   # incl. the battle quips (vpsub 6a6b0d0: -1, 1627/2801 skipped; 7211b5a: +1, Lucian 2077/271c)
        self.assertTrue(res.manifest["subtitle_option"])
        self.assertTrue(res.manifest["camp_option"])
        self.assertTrue(res.manifest["box_filter"])
        self.assertTrue(res.manifest["battle_quips"])
        self.assertEqual(len(res.manifest["subtitles"]["battle"]["copies"]), 33)  # pack copies (vpsub f607660)
        self.assertTrue(res.manifest["voice_collection"])
        self.assertFalse(res.manifest["turbo"])                     # opt-in (--turbo) since 2026-12-01
        self.assertEqual(res.manifest["subtitles"]["battle"]["voice_collection"]["lines"], 1056)   # vpsub df48dcf: +239 Voice Collection only (normal magic spell names); vpsub 6a6b0d0: -1 (1627/2801); 7211b5a: +1 (Lucian 2077/271c)
        battle = res.manifest["subtitles"]["battle"]
        self.assertEqual(len(battle["grown"]), 61)                 # voice packs and quip clips grown for their record
        self.assertLessEqual(battle["engine_stream"], battle["engine_slot"])
        self.assertEqual(battle["state"], 0x801FE100)
        self.assertFalse(list(self.tmp.glob("*.inject")))          # nothing to inject: no boot stub

        # verify_output must catch a modified non-voice byte (slot 1 = main program).
        import vpundub.build as B
        img = DiscImage(res.bin_path)
        us, base = B._archive(B._open(B.DEFAULT_CUE[("us", 1)]))
        jp, _ = B._archive(B._open(B.DEFAULT_CUE[("jp", 1)]))
        plan = B.build_plan(us, jp)
        new = B.apply_plan(us, jp, plan)
        tampered = dict(new)
        tampered[1] = us[1][:-1] + b"\x01"
        with self.assertRaises(BuildError):
            verify_output(img, us, jp, plan, tampered, log=lambda m: None)

    @need("us1")
    @need("jp1")
    def test_disc1_without_restorations(self):
        res = build_disc(1, out_dir=self.tmp / "nojp", patch=False, log=lambda m: None, jp_restore=False,
                         battle_subtitles=False, turbo=False)
        self.assertEqual(sha1_file(res.bin_path), NO_JP_SHA1[1])
        self.assertEqual(res.manifest["jp_restore"], [])
        self.assertFalse(res.manifest["battle_subtitles"])

    def test_rejects_wrong_input(self):
        bogus = self.tmp / "bogus.bin"
        bogus.write_bytes(bytes(2352 * 32))
        with self.assertRaises(BuildError):
            build_disc(1, us_path=bogus, jp_path=bogus, out_dir=self.tmp, patch=False, log=lambda m: None)


if __name__ == "__main__":
    unittest.main()
