"""The disc code, on a small image built here. The real game is not needed."""
import hashlib
import io
import os
import tempfile
import unittest
from unittest.mock import patch

from .. import Rom, disc, names, palettes, tables
from ..patch_data import BASE_EDITS, OPTION_EDITS
from ..pickups import PICKUPS

EXE_LBA = 30


def seed(**changes) -> disc.SeedData:
    values = dict(identity=disc.seed_identity("SEED", 1).hex(), options=list(OPTION_EDITS),
                  pickupsanity=True, intro_pickups=True, starting_access=0x04)
    return disc.SeedData(**{**values, **changes})


# Every option that rolls something, all at once.
ROLLED = dict(
    starting_life=1, boss_life={name: 120 for name, boss in tables.BOSSES.items() if boss.fill_sites},
    boss_attack={name: 2.5 for name in tables.BOSSES},
    weapon_scale={weapon: 2.0 for weapon in tables.WEAPON_ATTACKS},
    weaknesses={stage: [1, 0, 2, 3, 4, 5, 6, 7] for stage in names.STAGES},
    music=dict(zip(tables.MUSIC_PLACES, reversed(tables.THEMES))), palettes={"x": "crimson", "ultimate": "gold"})


def reader(exe: bytes):
    return lambda addr, length: exe[disc.EXE_HEADER + addr - disc.EXE_BASE:][:length]


def make_exe() -> bytes:
    exe = bytearray(bytes(range(1, 252)) * (disc.EXE_SIZE // 251 + 1))[:disc.EXE_SIZE]
    for _label, addr, old, _new in [*BASE_EDITS, *(e for g in OPTION_EDITS.values() for e in g)]:
        at = disc.EXE_HEADER + addr - disc.EXE_BASE
        exe[at:at + len(old) // 2] = bytes.fromhex(old)
    for boss in tables.BOSSES.values():
        for site in boss.fill_sites:
            at = disc.EXE_HEADER + site - disc.EXE_BASE
            exe[at:at + 2] = bytes([tables.BOSS_LIFE, 0])
    for address in tables.DAMAGE_TABLES:            # one point from everything, but
        at = disc.EXE_HEADER + address - disc.EXE_BASE
        exe[at:at + tables.DAMAGE_TABLE_LEN] = bytes([0, 1]) * 64
        exe[at + 2 * 0x01:at + 2 * 0x01 + 2] = bytes([0xFF, 3])     # bounces off
        exe[at + 2 * 0x02:at + 2 * 0x02 + 2] = bytes([0, 4])        # the weakness
        exe[at + 2 * 0x0B:at + 2 * 0x0B + 2] = bytes([0, 5])        # and charged
        exe[at + 2 * 0x16:at + 2 * 0x16 + 2] = bytes([0, 0x7F])     # an instant kill
        exe[at + 2 * 0x12:at + 2 * 0x12 + 2] = bytes([0, 0])        # harmless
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
            disc.build_edits(seed(options=options), reader(make_exe()))
            disc.build_edits(seed(options=options, **ROLLED), reader(make_exe()))

    def test_overlaps_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            disc.build_edits(seed(options=["stage_unlocks", "stage_unlocks"]), reader(make_exe()))

    def test_disc_options_all_have_edits(self) -> None:
        self.assertLessEqual(set(Rom.DISC_OPTIONS), set(OPTION_EDITS))

    def test_a_plain_seed_carries_no_rolled_edits(self) -> None:
        self.assertEqual(disc.value_edits(seed(), reader(make_exe())), [])

    def test_a_patch_file_from_before_the_options_still_opens(self) -> None:
        old = {k: v for k, v in seed()._asdict().items()
               if k in ("identity", "options", "pickupsanity", "starting_access")}
        disc.build_edits(disc.SeedData(**old), reader(make_exe()))

    def table(self, address: int, **changes) -> bytes:
        edits = {addr: data for _label, addr, data in disc.damage_edits(seed(**changes), reader(make_exe()))}
        return edits.get(address, b"")

    def test_weapon_damage_scales_real_damage_only(self) -> None:
        got = self.table(tables.MAVERICK_DAMAGE[names.OWL], weapon_scale={
            names.LIGHTNING_WEB: 2.0, names.FROST_TOWER: 2.0, "Nova Strike": 0.5, "X-Buster": 2.5})
        self.assertEqual(got[2 * 0x01 + 1], 3)              # still bounces off, untouched
        self.assertEqual((got[2 * 0x02 + 1], got[2 * 0x0B + 1]), (8, 10))
        self.assertEqual(got[2 * 0x16 + 1], 0x7F)
        self.assertEqual((got[0x00 * 2 + 1], got[2 * 0x12 + 1]), (3, 0))
        self.assertEqual(got[2 * 0x20 + 1], 1)              # not one of the rolled weapons

    def test_damage_never_reaches_zero_or_an_instant_kill(self) -> None:
        self.assertEqual((disc.scale_damage(1, 0.25), disc.scale_damage(100, 2.5)), (1, 0x7E))

    def test_weaknesses_move_plain_and_charged_together_and_only_on_mavericks(self) -> None:
        swap = {stage: [1, 0, 2, 3, 4, 5, 6, 7] for stage in names.STAGES}
        got = self.table(tables.MAVERICK_DAMAGE[names.BEAST], weaknesses=swap)
        self.assertEqual(got[2 * 0x01:2 * 0x01 + 4], bytes([0, 4, 0xFF, 3]))
        self.assertEqual((got[2 * 0x0A + 1], got[2 * 0x0B + 1]), (5, 1))
        changed = [a for _l, a, _d in disc.damage_edits(seed(weaknesses=swap), reader(make_exe()))]
        self.assertEqual(sorted(changed), sorted(tables.MAVERICK_DAMAGE.values()))

    def test_boss_tables(self) -> None:
        got = disc.option_tables(seed(boss_life={names.SPIDER: 77}, boss_attack={names.SPIDER: 1.5}))
        self.assertEqual((got[43], got[80 + 43]), (77, 48))
        self.assertEqual(sum(1 for b in got if b), 2)

    def test_boss_life_refuses_an_unexpected_program(self) -> None:
        with self.assertRaises(ValueError):
            disc.value_edits(seed(boss_life={names.SPIDER: 77}), reader(bytes(disc.EXE_SIZE)))

    def test_ap_block(self) -> None:
        block = disc.ap_block(seed())
        self.assertEqual(len(block), disc.AP_BLOCK_LEN)
        self.assertEqual((block[disc.OFF_ACCESS], block[disc.OFF_GREY]), (0x04, 0xFB))
        modes = block[disc.OFF_PICKUP_MODE:disc.OFF_PICKUP_MODE + len(PICKUPS)]
        self.assertFalse(any(modes))                             # every one is a check
        end = disc.OFF_PICKUP_TABLE + 2 * len(PICKUPS)
        self.assertEqual(block[end:end + 2], b"\x00\x00")       # the hook stops here
        plain = disc.ap_block(seed(pickupsanity=False))
        self.assertTrue(all(plain[disc.OFF_PICKUP_MODE:disc.OFF_PICKUP_MODE + len(PICKUPS)]))

    def test_a_patch_file_from_0_1_0_keeps_the_intro_ordinary(self) -> None:
        """Its seed has no locations there, so a check would swallow the pickup."""
        old = seed()._asdict()
        del old["intro_pickups"]
        block = disc.ap_block(disc.SeedData(**old))
        modes = block[disc.OFF_PICKUP_MODE:disc.OFF_PICKUP_MODE + len(PICKUPS)]
        self.assertEqual([p.stage == names.INTRO for p in PICKUPS], [bool(m) for m in modes])

    def test_identity_depends_on_seed_and_slot(self) -> None:
        self.assertEqual(len({disc.seed_identity(*a) for a in (("A", 1), ("A", 2), ("B", 1), ("A1", 1))}), 4)


class TestChoosingADisc(unittest.TestCase):
    """Through Archipelago's own settings, which check a path when it is read."""
    def patch_with(self, folder: str, rom_file: str) -> str:
        from .. import MMX4World
        path = os.path.join(folder, "AP_1_P1.apx4")
        made = Rom.MMX4Patch(path, player=1, player_name="P1", server="")
        made.seed = seed()
        made.write()
        group = type(MMX4World.settings)()
        group.rom_file = group.RomFile(rom_file)
        with patch.object(Rom, "base_image_path", lambda: group.rom_file), patch.object(Rom, "host_palettes", return_value={}), \
                patch("settings.no_gui", True), self.assertRaises(ValueError) as raised:
            Rom.MMX4Patch(path).patch(path[:-5] + ".cue")
        self.assertFalse(os.path.exists(path[:-5] + ".bin"))
        return str(raised.exception)

    def test_a_wrong_file_and_no_file_both_say_what_to_do(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            junk = os.path.join(folder, "aaa.bin")
            with open(junk, "wb") as f:
                f.write(b"not a disc")
            for rom_file, words in ((junk, "not a raw disc image"), (os.path.join(folder, "gone.bin"), "found or chosen")):
                message = self.patch_with(folder, rom_file)
                self.assertIn(words, message)
                self.assertIn("host.yaml", message)


class TestPalettes(unittest.TestCase):
    def test_the_table_the_hook_reads(self) -> None:
        pairs = palettes.recolor_pairs({"zero": "emerald"})
        self.assertEqual(list(pairs), [0x4D])
        table = disc.recolor_table(pairs)
        self.assertEqual((len(table), table[:4]), (disc.RECOLOR_LEN, bytes([0x4D, 0, 8, 0])))
        self.assertEqual(table[4:6], bytes([8, 0]))             # entry 4, the first red one
        self.assertEqual(table[4 + 8 * 4:4 + 8 * 4 + 2], b"\0\0")       # then the end

    def test_faces_and_hair_are_never_repainted(self) -> None:
        for name, target in palettes.TARGETS.items():
            for palette in target.palettes:
                self.assertEqual(len(palette.stock), 16)
                self.assertFalse(set(palette.repaint) & {0, 1, 2, 3}, name)
        self.assertFalse(set(palettes.TARGETS["zero"].palettes[0].repaint) & {12, 13, 14, 15})

    def test_vanilla_changes_nothing(self) -> None:
        self.assertEqual(palettes.recolor_pairs({"x": "vanilla", "ultimate": "vanilla"}), {})

    def test_shading_survives(self) -> None:
        stock = palettes.TARGETS["x"].palettes[0].stock[12:16]
        for preset in palettes.PRESETS:
            light = [sum(palettes._to_rgb(palettes.repaint(c, preset))) for c in stock]
            self.assertEqual(light, sorted(light, reverse=True), preset)

    def test_host_yaml_wins_only_with_a_real_colour(self) -> None:
        seed = {"x": "gold", "ultimate": "vanilla"}
        settle = palettes.settle
        self.assertEqual(settle(seed, {"x": "unset", "ultimate": "vanilla"}, "P"), seed)
        self.assertEqual(settle(seed, {"x": "vanilla"}, "P")["x"], "gold")
        self.assertEqual(settle(seed, {"x": " Teal "}, "P")["x"], "teal")
        self.assertIn(settle(seed, {"ultimate": "random"}, "P")["ultimate"], palettes.PRESETS)
        self.assertEqual(settle(seed, {"zero": "teal"}, "P"), seed)     # not on an X seed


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
            for _label, addr, data in disc.build_edits(seed(), reader(self.exe)):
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
            with patch.object(Rom, "base_image_path", return_value=source), \
                    patch.object(Rom, "host_palettes", return_value={}):
                meta, result = Patch.create_rom_file(path)
            self.assertEqual((meta["player"], result), (1, path[:-5] + ".cue"))
            with open(result) as cue:
                self.assertIn('FILE "AP_1_P1.bin" BINARY', cue.read())
            self.assertTrue(os.path.exists(path[:-5] + ".bin"))
