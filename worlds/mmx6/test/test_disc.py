"""Disc-patch tests.

These need the vanilla disc image, which is never committed, so they skip
cleanly when it is absent. That is deliberate: the patch is the one part of
this world that cannot be checked from source alone, and a silent pass would
be worse than a skip.
"""
import hashlib
import mmap
import os
import unittest

from .. import disc
from ..Rom import ACCEPTED_HASHES, HASH_US_DEV, HASH_US_REDUMP

ROM = r"C:\Users\Ivor\Documents\Game Modding\Games\Megaman X6\Megaman X6.bin"
have_rom = os.path.exists(ROM)

# The canonical Redump dump. Not required - it is a second,
# independently sourced image, there to prove the offsets are not an
# accident of the development copy - so these tests skip when absent.
REDUMP = (r"C:\Users\Ivor\Documents\Game Modding\Games\redump-rev1"
          r"\Mega Man X6 (USA) (Rev 1)\Mega Man X6 (USA) (Rev 1).bin")
have_redump = os.path.exists(REDUMP)


class TestGeometry(unittest.TestCase):
    """Address mapping, checkable without the disc."""

    def test_the_exe_and_overlay_regions_do_not_overlap_on_disc(self) -> None:
        exe_last = disc.addr_to_disc(disc.EXE_TEXT_END - 1, disc.REGION_EXE)
        rock_first = disc.addr_to_disc(0, disc.REGION_ROCK)
        self.assertLess(exe_last, rock_first)

    def test_a_ram_address_is_rejected_for_the_overlay_region(self) -> None:
        # Overlays must be addressed by CONTAINER OFFSET: each loads to a
        # different RAM address, so a RAM address alone does not identify
        # overlay code. Passing one must fail rather than silently patch.
        with self.assertRaises(ValueError):
            disc.addr_to_disc(0x800F0000, disc.REGION_ROCK)

    def test_out_of_range_addresses_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            disc.addr_to_disc(0x80000000, disc.REGION_EXE)
        with self.assertRaises(ValueError):
            disc.addr_to_disc(disc.ROCK_SIZE, disc.REGION_ROCK)

    def test_the_ap_byte_fits_a_signed_immediate(self) -> None:
        # The patch changes a 16-bit immediate, so the offset has to fit one.
        self.assertTrue(0 <= disc.AP_WEAPONS_OFF <= 0x7FFF)
        self.assertEqual(disc.AP_WEAPONS_OFF, 0xAB)
        self.assertEqual(disc.BEATEN_OFF, 0x60)

    def test_every_a1_edit_changes_only_the_immediate(self) -> None:
        # Same opcode, same registers - only the 16-bit immediate moves. If an
        # edit ever changes anything else, the patch is wrong.
        for label, _where, _region, van, pat in disc.A1_EDITS:
            v = int.from_bytes(van, "little")
            p = int.from_bytes(pat, "little")
            self.assertEqual(v >> 16, p >> 16, f"{label} changed more than the immediate")
            self.assertEqual(v & 0xFFFF, disc.BEATEN_OFF, label)
            self.assertEqual(p & 0xFFFF, disc.AP_WEAPONS_OFF, label)


def expected_changes() -> dict[int, int]:
    """{disc offset: patched byte} for every byte the base patch changes."""
    out: dict[int, int] = {}
    for _label, where, region, van, pat in disc.BASE_DECLARED:
        for i, (v, p) in enumerate(zip(van, pat)):
            if v != p:
                out[disc.addr_to_disc(where + i, region)] = p
    return out


@unittest.skipUnless(have_rom, "vanilla disc image not present")
class TestAgainstTheRealDisc(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # Memory-mapped rather than read. The image is 600MB and patching it
        # needs two more copies; reading a third into the fixture pushed peak
        # use past what this machine can COMMIT (not past its physical RAM)
        # whenever other large applications are open, and the tests then died
        # with MemoryError - which reads as a patch regression when nothing is
        # wrong. A mapping is file-backed and costs no commit, and bytes(...)
        # of a slice behaves identically for every assertion here.
        cls._fh = open(ROM, "rb")
        cls.rom = mmap.mmap(cls._fh.fileno(), 0, access=mmap.ACCESS_READ)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.rom.close()
        cls._fh.close()

    def patch(self):
        """apply_basepatch, or skip if the machine cannot spare the memory.

        A check that could not RUN must not be reported as a check that
        FAILED - that is how a release gate learns to cry wolf.
        """
        try:
            return disc.apply_basepatch(self.rom)
        except MemoryError:
            self.skipTest("not enough memory to hold two copies of a 600MB "
                          "image; close other large applications")

    def test_the_accepted_hash_is_this_image(self) -> None:
        self.assertEqual(hashlib.md5(self.rom).hexdigest(), HASH_US_DEV)
        self.assertIn(HASH_US_DEV, ACCEPTED_HASHES)

    def test_every_base_site_holds_the_vanilla_bytes_we_expect(self) -> None:
        for label, where, region, van, _pat in disc.BASE_DECLARED:
            off = disc.addr_to_disc(where, region)
            self.assertEqual(bytes(self.rom[off:off + len(van)]), van, label)

    def test_the_patch_touches_exactly_the_declared_bytes(self) -> None:
        # Every changed user byte must be one a declared edit changes, every
        # declared change must land, and every touched sector must carry new
        # parity. Derived from BASE_DECLARED rather than stated as a count,
        # so a new base site cannot pass by accident and an undeclared one
        # cannot hide - the sector set is asserted explicitly below too.
        out = self.patch()
        self.assertEqual(len(out), len(self.rom))
        expected = expected_changes()
        self.assertEqual(sorted({o // disc.SECTOR_RAW for o in expected}),
                         [211019, 211021, 211055, 211062, 211605, 211614])

        # Compare sector by sector rather than byte by byte. The obvious
        # version - a list comprehension over range(len(out)) - is a 600
        # MILLION iteration Python loop that also allocates a list of every
        # differing index, and it really did fail with MemoryError under load.
        # Slicing hands the comparison to C and keeps memory flat, while still
        # proving the whole image was checked, which is the point of the test.
        sectors = [n for n in range(len(out) // disc.SECTOR_RAW)
                   if out[n * disc.SECTOR_RAW:(n + 1) * disc.SECTOR_RAW]
                   != self.rom[n * disc.SECTOR_RAW:(n + 1) * disc.SECTOR_RAW]]
        self.assertEqual(sectors,
                         sorted({o // disc.SECTOR_RAW for o in expected}),
                         "patch changed the wrong sectors")

        for sec in sectors:
            base = sec * disc.SECTOR_RAW
            differing = [i for i in range(disc.SECTOR_RAW)
                         if out[base + i] != self.rom[base + i]]
            user = {base + i for i in differing
                    if disc.USER_OFF <= i < disc.USER_OFF + disc.USER_LEN}
            self.assertEqual(user, {o for o in expected if o // disc.SECTOR_RAW == sec},
                             f"sector {sec} changed bytes no edit declares")
            for off in user:
                self.assertEqual(out[off], expected[off])
            # EDC/ECC must be regenerated too, or the emulator's disc layer
            # error-corrects the edit straight back to vanilla.
            self.assertGreater(len(differing) - len(user), 0,
                               f"sector {sec} has no parity change")

    def test_patching_an_already_patched_image_is_refused(self) -> None:
        out = self.patch()
        with self.assertRaises(ValueError):
            disc.apply_basepatch(out)

    def test_the_patch_is_deterministic(self) -> None:
        # Hash rather than compare: two 600MB results plus the source held at
        # once is 1.8GB for an assertion that a 32-byte digest settles.
        first = hashlib.md5(self.patch()).hexdigest()
        second = hashlib.md5(self.patch()).hexdigest()
        self.assertEqual(first, second)


@unittest.skipUnless(have_redump, "Redump (USA) (Rev 1) image not present")
class TestAgainstTheRedumpImage(unittest.TestCase):
    """The patch must work on the dump players actually have, not just ours.

    This is the check that retired the single-hash restriction. Every offset
    was derived on the development image, so until a second, independently
    sourced image was patched they were only ever known-good on one file.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls._fh = open(REDUMP, "rb")
        cls.rom = mmap.mmap(cls._fh.fileno(), 0, access=mmap.ACCESS_READ)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.rom.close()
        cls._fh.close()

    def test_it_is_the_redump_dump_we_claim_support_for(self) -> None:
        self.assertEqual(hashlib.md5(self.rom).hexdigest(), HASH_US_REDUMP)
        self.assertIn(HASH_US_REDUMP, ACCEPTED_HASHES)

    def test_every_base_site_holds_the_vanilla_bytes_we_expect(self) -> None:
        for label, where, region, van, _pat in disc.BASE_DECLARED:
            off = disc.addr_to_disc(where, region)
            self.assertEqual(bytes(self.rom[off:off + len(van)]), van, label)

    def test_the_patch_touches_the_same_sectors(self) -> None:
        try:
            out = disc.apply_basepatch(self.rom)
        except MemoryError:
            self.skipTest("not enough memory to hold two copies of a 600MB "
                          "image; close other large applications")
        self.assertEqual(len(out), len(self.rom))
        sectors = [n for n in range(len(out) // disc.SECTOR_RAW)
                   if out[n * disc.SECTOR_RAW:(n + 1) * disc.SECTOR_RAW]
                   != self.rom[n * disc.SECTOR_RAW:(n + 1) * disc.SECTOR_RAW]]
        self.assertEqual(sectors, [211019, 211021, 211055, 211062, 211605, 211614])
        for where, payload, region in disc.BASE_EDITS:
            for i, b in enumerate(payload):
                self.assertEqual(out[disc.addr_to_disc(where + i, region)], b)
