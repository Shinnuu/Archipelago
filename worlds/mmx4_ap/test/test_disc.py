"""The disc code, on a small image built here. The real game is not needed."""
import hashlib
import io
import os
import tempfile
import unittest
from unittest.mock import patch

from .. import Rom, disc, names
from ..patch_data import BASE_EDITS, OPTION_EDITS
from ..pickups import PICKUPS

EXE_LBA = 30


def seed(**changes) -> disc.SeedData:
    values = dict(identity=disc.seed_identity("SEED", 1).hex(), options=list(OPTION_EDITS),
                  pickupsanity=True, starting_access=0x04)
    return disc.SeedData(**{**values, **changes})


def make_exe() -> bytes:
    exe = bytearray(bytes(range(1, 252)) * (disc.EXE_SIZE // 251 + 1))[:disc.EXE_SIZE]
    for _label, addr, old, _new in [*BASE_EDITS, *(e for g in OPTION_EDITS.values() for e in g)]:
        at = disc.EXE_HEADER + addr - disc.EXE_BASE
        exe[at:at + len(old) // 2] = bytes.fromhex(old)
    return bytes(exe)


def make_image(exe: bytes) -> bytes:
    count = EXE_LBA + len(exe) // disc.USER_LEN + 2
    user = bytearray(count * disc.USER_LEN)

    def record(name: bytes, lba: int, size: int) -> bytes:
        body = bytearray(33 + len(name) + (len(name) + 1) % 2)
        body[0] = len(body)
        body[2:6], body[10:14] = lba.to_bytes(4, "little"), size.to_bytes(4, "little")
        body[32] = len(name)
        body[33:33 + len(name)] = name
        return bytes(body)

    volume = 16 * disc.USER_LEN
    user[volume + 1:volume + 6] = b"CD001"
    root = record(b"\x00", 20, 2 * disc.USER_LEN)
    user[volume + 156:volume + 156 + len(root)] = root
    listing = 21 * disc.USER_LEN                    # the second sector of the directory
    entry = record(disc.EXE_NAME, EXE_LBA, len(exe))
    user[20 * disc.USER_LEN:20 * disc.USER_LEN + len(root)] = root
    user[listing:listing + len(entry)] = entry
    user[EXE_LBA * disc.USER_LEN:EXE_LBA * disc.USER_LEN + len(exe)] = exe
    out = bytearray()
    for lba in range(count):
        sector = bytearray(disc.SECTOR_RAW)
        sector[:12], sector[15] = disc.SYNC, 2
        sector[24:24 + disc.USER_LEN] = user[lba * disc.USER_LEN:(lba + 1) * disc.USER_LEN]
        out += sector
    return bytes(out)


def checksum(image: bytes, lba: int) -> int:
    """The sector's EDC, worked out bit by bit rather than with the code's table."""
    crc = 0
    for value in image[lba * disc.SECTOR_RAW + 0x10:lba * disc.SECTOR_RAW + 0x818]:
        crc ^= value
        for _ in range(8):
            crc = crc >> 1 ^ (0xD8018001 if crc & 1 else 0)
    return crc


def stored_checksum(image: bytes, lba: int) -> int:
    at = lba * disc.SECTOR_RAW + 0x818
    return int.from_bytes(image[at:at + 4], "little")


class TestEdits(unittest.TestCase):
    def test_every_option_combination_builds_without_overlap(self) -> None:
        for options in ([], *([o] for o in OPTION_EDITS), list(OPTION_EDITS)):
            disc.build_edits(seed(options=options))

    def test_overlaps_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            disc.build_edits(seed(options=["stage_unlocks", "stage_unlocks"]))

    def test_disc_options_all_have_edits(self) -> None:
        self.assertEqual(set(Rom.DISC_OPTIONS), set(OPTION_EDITS))

    def test_ap_block(self) -> None:
        block = disc.ap_block(seed())
        self.assertEqual(len(block), disc.AP_BLOCK_LEN)
        self.assertEqual((block[disc.OFF_ACCESS], block[disc.OFF_GREY]), (0x04, 0xFB))
        modes = block[disc.OFF_PICKUP_MODE:disc.OFF_PICKUP_MODE + len(PICKUPS)]
        self.assertEqual([p.stage == names.INTRO for p in PICKUPS], [bool(m) for m in modes])
        end = disc.OFF_PICKUP_TABLE + 2 * len(PICKUPS)
        self.assertEqual(block[end:end + 2], b"\x00\x00")       # the hook stops here
        plain = disc.ap_block(seed(pickupsanity=False))
        self.assertTrue(all(plain[disc.OFF_PICKUP_MODE:disc.OFF_PICKUP_MODE + len(PICKUPS)]))

    def test_identity_depends_on_seed_and_slot(self) -> None:
        self.assertEqual(len({disc.seed_identity(*a) for a in (("A", 1), ("A", 2), ("B", 1), ("A1", 1))}), 4)


class TestImage(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.exe = make_exe()
        cls.image = make_image(cls.exe)

    def setUp(self) -> None:
        patcher = patch.object(disc, "EXE_SHA1", hashlib.sha1(self.exe).hexdigest())
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, folder: str, data: bytes) -> str:
        path = os.path.join(folder, "base.bin")
        with open(path, "wb") as f:
            f.write(data)
        return path

    def test_finds_the_program_wherever_it_starts(self) -> None:
        self.assertEqual(disc.find_exe(io.BytesIO(self.image)), EXE_LBA)

    def test_refusals_say_why(self) -> None:
        for data, words in (
                (b"FILE \"x.bin\" BINARY", "not a raw disc image"),
                (self.image[:disc.SECTOR_RAW * 40], "ends too early"),
                (self.image.replace(b"SLUS_005.61", b"SLUS_013.34"), "not Mega Man X4"),
                (make_image(b"\xff" + self.exe[1:]), "has been modified")):
            with self.subTest(words), self.assertRaisesRegex(disc.WrongImage, words):
                disc.find_exe(io.BytesIO(data))

    def test_patch_then_refuse_to_patch_again(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            source = self.write(folder, self.image)
            target = os.path.join(folder, "out.bin")
            sectors = Rom.write_disc(source, target, seed())
            with open(source, "rb") as f:
                self.assertEqual(f.read(), self.image)          # the original is untouched
            self.assertEqual(sorted(os.listdir(folder)), ["base.bin", "out.bin"])
            with open(target, "rb") as f:
                patched = f.read()
            self.assertEqual(len(patched), len(self.image))
            for lba in range(len(patched) // disc.SECTOR_RAW):
                span = slice(lba * disc.SECTOR_RAW, (lba + 1) * disc.SECTOR_RAW)
                self.assertEqual(patched[span] == self.image[span], lba not in sectors, lba)
            for lba in sectors:
                self.assertEqual(checksum(patched, lba), stored_checksum(patched, lba), lba)
                parity = patched[lba * disc.SECTOR_RAW + 0x81C:(lba + 1) * disc.SECTOR_RAW]
                self.assertTrue(any(parity[:172]) and any(parity[172:]), lba)
            for _label, addr, data in disc.build_edits(seed()):
                for i, value in enumerate(data):
                    self.assertEqual(patched[disc.disc_offset(EXE_LBA, addr + i)], value)
            with open(target, "rb") as f, self.assertRaisesRegex(disc.WrongImage, "already patched"):
                disc.find_exe(f)

    def test_a_failure_leaves_no_disc_behind(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            source = self.write(folder, self.image)
            with patch.object(disc, "apply_edits", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    Rom.write_disc(source, os.path.join(folder, "out.bin"), seed())
            self.assertEqual(os.listdir(folder), ["base.bin"])

    def test_patch_file_round_trip_makes_a_disc_and_a_cue(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            source = self.write(folder, self.image)
            path = os.path.join(folder, "AP_1_P1.apx4")
            made = Rom.MMX4Patch(path, player=1, player_name="P1", server="")
            made.seed = seed()
            made.write()
            import Patch
            with patch.object(Rom, "base_image_path", return_value=source):
                meta, result = Patch.create_rom_file(path)
            self.assertEqual((meta["player"], result), (1, path[:-5] + ".cue"))
            with open(result) as cue:
                self.assertIn('FILE "AP_1_P1.bin" BINARY', cue.read())
            self.assertTrue(os.path.exists(path[:-5] + ".bin"))
