"""Vanilla grant suppression - issue 11 (and issue 4, the Zero unlock).

Before this, the game granted every armor piece, tank, Heart Tank gauge step
and Reploid reward on its own and the client only ever ORed on top, so a
player had the complete Blade Armor an hour before the Blade Armor Arms item
existed and every "holding back" line in the client described an item they
were already wearing.

The fix is nine one-word disc edits in the base patch, plus one under
`zero_unlock` and one under `parts_in_pool`, in the A1 shape: same instruction, a new immediate (or a NOP,
or a branch made unconditional). What these tests pin:

  * the SHAPE of every edit - that each changes exactly what the design says
    and nothing else, checkable without the disc;
  * that the sites are where we say, unique in their container, and hold the
    vanilla words we declare (needs the disc; skips without it);
  * the client's side of the contract - capsule and tank checks come from the
    record bytes on a suppressed disc and from the save bytes on an older
    one, a record is never read before the session has zeroed it once, and
    the records are zeroed on the title screen.
"""
import asyncio
import mmap
import os
import unittest
from types import SimpleNamespace

from .. import client as client_module
from .. import disc, names
from ..client import (GRANT_PROBE_PATCHED, GRANT_PROBE_VANILLA,
                      OFF_AP_CAPSULE_RECORD, OFF_AP_TANK_RECORD,
                      OFF_AP_TANK_RECORD_BITS, OFF_ARMOR_PARTS, OFF_HEARTS,
                      OFF_SCREEN, OFF_TANKS, RECORD_SPAN, SAVE_BASE, SAVE_LEN,
                      SCREEN_GAME_START, TANK_RECORD_MASK, MMX6Client)
from ..locations import location_table
from ..options import MMX6Options
from ..Rom import QOL_OPTIONS, qol_features
from .test_disc import REDUMP, ROM, have_redump, have_rom

# Every site this feature can put on a disc, whatever the options.
ALL_GRANT_EDITS = (disc.GRANT_EDITS + disc.QOL_EDITS["zero_unlock"]
                   + disc.QOL_EDITS["parts_in_pool"])

LBU, SB, SH, BNE, BEQ, ORI = 0x24, 0x28, 0x29, 0x05, 0x04, 0x0D
V0, V1, A2, A3, S0, ZERO = 2, 3, 6, 7, 16, 0


def word(b: bytes) -> int:
    return int.from_bytes(b, "little")


def fields(w: int) -> tuple[int, int, int, int]:
    return w >> 26, (w >> 21) & 31, (w >> 16) & 31, w & 0xFFFF


def edit(label: str):
    for e in disc.GRANT_EDITS + disc.QOL_EDITS["parts_in_pool"]:
        if e[0] == label:
            return e
    raise KeyError(label)


class TestTheEditShapes(unittest.TestCase):
    """Checkable without the disc: each edit changes exactly what it claims."""

    def test_there_are_nine_base_sites_and_all_are_one_word(self) -> None:
        self.assertEqual(len(disc.GRANT_EDITS), 9)
        for label, _w, _r, van, pat in disc.GRANT_EDITS:
            self.assertEqual(len(van), 4, label)
            self.assertEqual(len(pat), 4, label)
            self.assertNotEqual(van, pat, label)

    def test_the_capsule_rmw_is_redirected_whole(self) -> None:
        # Both the load and the store move from 0x39 to the record byte, so
        # the record is pure - never a snapshot of the vanilla byte.
        load = edit("armor capsule grant, load")
        store = edit("armor capsule grant, store")
        for e, op in ((load, LBU), (store, SB)):
            vop, vrs, vrt, vimm = fields(word(e[3]))
            pop, prs, prt, pimm = fields(word(e[4]))
            self.assertEqual((vop, vrs, vrt), (op, A2, V1), e[0])
            self.assertEqual((pop, prs, prt), (op, A2, V1), e[0])
            self.assertEqual(vimm, disc.ARMOR_PARTS_OFF, e[0])
            self.assertEqual(pimm, disc.AP_CAPSULE_RECORD_OFF, e[0])
        self.assertEqual(load[1], 0x80051F5C)
        self.assertEqual(store[1], 0x80051F6C)

    def test_the_tank_stores_move_and_their_loads_do_not(self) -> None:
        # Only the `sh` moves. The load stays on the vanilla halfword by
        # design (a re-touch takes the first-pickup path), and that is what
        # makes the tank record a snapshot the client has to subtract from.
        bases = {"Sub Tank grant": A2, "W Tank grant": S0, "EX Tank grant": A3}
        for label, base in bases.items():
            _l, _w, _r, van, pat = edit(label)
            vop, vrs, vrt, vimm = fields(word(van))
            pop, prs, prt, pimm = fields(word(pat))
            self.assertEqual((vop, vrs, vrt), (SH, base, V0), label)
            self.assertEqual((pop, prs, prt), (SH, base, V0), label)
            self.assertEqual(vimm, disc.TANKS_HALF_OFF, label)
            self.assertEqual(pimm, disc.AP_TANK_RECORD_OFF, label)
        # No GRANT edit touches a load of the tank halfword.
        for label, _w, _r, van, _p in disc.GRANT_EDITS:
            op, _rs, _rt, imm = fields(word(van))
            self.assertFalse(op in (LBU, 0x25) and imm == disc.TANKS_HALF_OFF,
                             f"{label} redirects a tank load")

    def test_the_tank_record_halfword_is_aligned(self) -> None:
        # A misaligned `sh` raises an address-error exception on the R3000.
        self.assertEqual(disc.AP_TANK_RECORD % 2, 0)
        self.assertEqual(disc.AP_TANK_RECORD_OFF % 2, 0)

    def test_the_records_live_inside_the_ap_block_and_not_on_ap_weapons(self) -> None:
        block_lo, block_hi = 0x800CCF7B, 0x800CCF7B + 29
        for addr in (disc.AP_CAPSULE_RECORD, disc.AP_TANK_RECORD,
                     disc.AP_TANK_RECORD + 1):
            self.assertTrue(block_lo <= addr < block_hi, hex(addr))
            self.assertNotEqual(addr, disc.AP_WEAPONS)
        self.assertNotEqual(disc.AP_CAPSULE_RECORD, disc.AP_TANK_RECORD + 1)

    def test_the_gauge_increments_become_nops_in_a_delay_slot(self) -> None:
        for label in ("Heart Tank gauge increment", "Energy Up gauge increment"):
            _l, _w, _r, van, pat = edit(label)
            op, rs, rt, imm = fields(word(van))
            self.assertEqual((op, rs, rt, imm), (SB, A3, V0, 0), label)
            self.assertEqual(pat, bytes(4), label)

    def test_the_mission_report_branches_become_unconditional(self) -> None:
        # `bne v1, zero, +N` -> `beq zero, zero, +N`. The OFFSET is the part
        # that must not move: it is what lands on the loop's continue label.
        for label in ("Mission Report: Life Up reward",
                      "Mission Report: Energy Up reward",
                      "Mission Report: Part reward"):
            _l, where, region, van, pat = edit(label)
            self.assertEqual(region, disc.REGION_ROCK, label)
            vop, vrs, vrt, vimm = fields(word(van))
            pop, prs, prt, pimm = fields(word(pat))
            self.assertEqual((vop, vrs, vrt), (BNE, V1, ZERO), label)
            self.assertEqual((pop, prs, prt), (BEQ, ZERO, ZERO), label)
            self.assertEqual(vimm, pimm, label)
            self.assertGreater(vimm, 0, label)

    def test_nothing_overlaps_a1_or_any_option_edit(self) -> None:
        spans: dict[int, str] = {}
        for _l, where, region, van, _p in disc.A1_EDITS + disc.GRANT_EDITS:
            for i in range(len(van)):
                off = disc.addr_to_disc(where + i, region)
                self.assertNotIn(off, spans, f"overlap with {spans.get(off)}")
                spans[off] = f"{region}:{where:X}"
        others = [e for group in disc.QOL_EDITS.values() for e in group]
        others += disc.ENDGAME_GATE_EDITS
        for _l, where, region, van, _p in others:
            for i in range(len(van)):
                self.assertNotIn(disc.addr_to_disc(where + i, region), spans)


def options_with(**on: int) -> SimpleNamespace:
    """The options qol_features reads, all off except the ones named."""
    ns = SimpleNamespace()
    for option in QOL_OPTIONS:
        setattr(ns, option, SimpleNamespace(value=on.get(option, 0)))
    ns.disabled_nightmare_effects = SimpleNamespace(effects=set())
    ns.nightmare_wall_always_open = False
    return ns


class TestThePartsFollowTheirOption(unittest.TestCase):
    """With Parts out of the pool the client never grants one, so a disc that
    also stopped the Mission Report would remove all 24 from the game."""

    PART = "Mission Report: Part reward"

    def test_the_site_is_not_in_the_base_patch(self) -> None:
        self.assertNotIn(self.PART, [e[0] for e in disc.BASE_DECLARED])
        self.assertNotIn(0x0D2488, [where for where, _p, region
                                    in disc.BASE_EDITS
                                    if region == disc.REGION_ROCK])

    def test_the_option_drives_the_group(self) -> None:
        self.assertEqual(QOL_OPTIONS["parts_in_pool"], "parts_in_pool")
        self.assertTrue(MMX6Options.type_hints["parts_in_pool"].default)
        on = disc.qol_edits(qol_features(options_with(parts_in_pool=1)))
        off = disc.qol_edits(qol_features(options_with(parts_in_pool=0)))
        self.assertIn(self.PART, [e[0] for e in on])
        self.assertNotIn(self.PART, [e[0] for e in off])

    def test_the_gauge_rewards_do_not_follow_it(self) -> None:
        # The client owns both gauges on every seed, so these two stay base.
        base = [e[0] for e in disc.BASE_DECLARED]
        self.assertIn("Mission Report: Life Up reward", base)
        self.assertIn("Mission Report: Energy Up reward", base)


class TestTheZeroUnlockEdit(unittest.TestCase):
    """Issue 4: the game must not hand out an item the seed placed."""

    def test_it_zeroes_the_ori_immediate_and_nothing_else(self) -> None:
        group = disc.QOL_EDITS["zero_unlock"]
        self.assertEqual(len(group), 1)
        _l, where, region, van, pat = group[0]
        self.assertEqual((where, region), (0x8001E5A0, disc.REGION_EXE))
        vop, vrs, vrt, vimm = fields(word(van))
        pop, prs, prt, pimm = fields(word(pat))
        self.assertEqual((vop, vrs, vrt, vimm), (ORI, V1, V1, 0x10))
        self.assertEqual((pop, prs, prt, pimm), (ORI, V1, V1, 0))

    def test_the_option_drives_the_group(self) -> None:
        self.assertEqual(QOL_OPTIONS["zero_unlock"], "zero_unlock")
        self.assertIn("zero_unlock", MMX6Options.type_hints)
        self.assertTrue(MMX6Options.type_hints["zero_unlock"].default,
                        "Zero is an item by default, so the edit must be too")

        self.assertIn("zero_unlock",
                      qol_features(options_with(zero_unlock=1)))
        self.assertNotIn("zero_unlock",
                         qol_features(options_with(zero_unlock=0)))


def _context_words(where: int, region: str, n: int = 8) -> tuple[int, int]:
    """Container byte range for n words starting at an edit site."""
    if region == disc.REGION_EXE:
        start = disc.EXE_HDR + where - disc.EXE_TADDR
    else:
        start = where
    return start, start + 4 * n


def _container(rom, region: str) -> bytes:
    """The whole EXE text or ROCK container, de-sectored from the image."""
    lba, size = ((disc.EXE_LBA, disc.EXE_SIZE) if region == disc.REGION_EXE
                 else (disc.ROCK_LBA, disc.ROCK_SIZE))
    out = bytearray()
    for sec in range((size + disc.USER_LEN - 1) // disc.USER_LEN):
        base = (lba + sec) * disc.SECTOR_RAW + disc.USER_OFF
        out += rom[base:base + disc.USER_LEN]
    return bytes(out[:size])


@unittest.skipUnless(have_rom, "vanilla disc image not present")
class TestTheSitesOnTheDisc(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._fh = open(ROM, "rb")
        cls.rom = mmap.mmap(cls._fh.fileno(), 0, access=mmap.ACCESS_READ)
        cls.containers = {r: _container(cls.rom, r)
                          for r in (disc.REGION_EXE, disc.REGION_ROCK)}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.rom.close()
        cls._fh.close()

    def test_every_site_holds_its_declared_vanilla_word(self) -> None:
        for label, where, region, van, _p in (
                ALL_GRANT_EDITS):
            off = disc.addr_to_disc(where, region)
            self.assertEqual(bytes(self.rom[off:off + 4]), van, label)

    def test_every_site_is_unique_in_its_container(self) -> None:
        # "No second copy in ROCK" is a claim the endgame-gate work found to
        # be false for the front-end overlay's souls sites, so it is asserted
        # here for each grant site rather than assumed: the 8-word context
        # around each site occurs exactly once in its own container.
        for label, where, region, _v, _p in (
                ALL_GRANT_EDITS):
            blob = self.containers[region]
            lo, hi = _context_words(where, region)
            needle = blob[lo:hi]
            self.assertEqual(blob.count(needle), 1, label)

    def test_a_patched_image_carries_every_grant_edit(self) -> None:
        try:
            out = disc.apply_basepatch(self.rom)
        except MemoryError:
            self.skipTest("not enough memory for two copies of the image")
        for label, where, region, _v, pat in disc.GRANT_EDITS:
            off = disc.addr_to_disc(where, region)
            self.assertEqual(out[off:off + 4], pat, label)


@unittest.skipUnless(have_redump, "Redump image not present")
class TestTheSitesOnTheRedumpImage(unittest.TestCase):
    def test_every_site_holds_its_declared_vanilla_word(self) -> None:
        with open(REDUMP, "rb") as fh:
            rom = mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ)
            try:
                for label, where, region, van, _p in (
                        ALL_GRANT_EDITS):
                    off = disc.addr_to_disc(where, region)
                    self.assertEqual(bytes(rom[off:off + 4]), van, label)
            finally:
                rom.close()


# ---- the client's half -------------------------------------------------------

class FakeItem:
    def __init__(self, name: str) -> None:
        self.name = name
        self.item = name


class FakeCtx:
    def __init__(self, items=(), checked=()) -> None:
        self.items_received = [FakeItem(i) for i in items]
        self.item_names = type(
            "N", (), {"lookup_in_game": staticmethod(lambda i: i)})
        self.checked_locations = {location_table[c] for c in checked}
        self.slot_data = {}
        self.finished_game = False


STAGE = names.WOLFANG
PART_BIT = names.ARMOR_PART_BIT[names.STAGE_ARMOR_PART[STAGE]]
CAPSULE = location_table[names.capsule_location(STAGE)]
TANK_STAGE = names.SHELDON
TANK_BIT = names.TANK_BIT[TANK_STAGE]
TANK = location_table[names.tank_location(TANK_STAGE)]


def suppressed_client() -> MMX6Client:
    c = MMX6Client()
    c.grants_suppressed = True
    c.records_cleared = True
    return c


class TestDetectionFromTheRecords(unittest.TestCase):
    def test_a_recorded_capsule_touch_is_a_check(self) -> None:
        save = bytearray(SAVE_LEN)
        save[OFF_AP_CAPSULE_RECORD] = PART_BIT
        self.assertEqual(suppressed_client()._detect(FakeCtx(), bytes(save)),
                         {CAPSULE})

    def test_the_save_bit_alone_is_not_a_check_on_a_suppressed_disc(self) -> None:
        # Only the client writes 0x39 on such a disc, so reading it would turn
        # every AP armor grant into a phantom check - the bug in reverse.
        save = bytearray(SAVE_LEN)
        save[OFF_ARMOR_PARTS] = PART_BIT
        self.assertEqual(suppressed_client()._detect(FakeCtx(), bytes(save)),
                         set())

    def test_a_bit_in_both_is_an_ap_grant_and_not_a_check(self) -> None:
        save = bytearray(SAVE_LEN)
        save[OFF_AP_CAPSULE_RECORD] = PART_BIT
        save[OFF_ARMOR_PARTS] = PART_BIT
        self.assertEqual(suppressed_client()._detect(FakeCtx(), bytes(save)),
                         set())

    def test_a_tank_touch_is_read_from_the_record_high_byte(self) -> None:
        save = bytearray(SAVE_LEN)
        save[OFF_AP_TANK_RECORD_BITS] = TANK_BIT
        self.assertEqual(suppressed_client()._detect(FakeCtx(), bytes(save)),
                         {TANK})

    def test_the_tank_snapshot_subtracts_what_ap_already_granted(self) -> None:
        # The record is `vanilla-at-touch | touched`, so a touch of Sheldon's
        # W Tank while Yammark's Sub Tank was already granted records both.
        # Only the W Tank is new.
        other = names.TANK_BIT[names.YAMMARK]
        save = bytearray(SAVE_LEN)
        save[OFF_TANKS] = other
        save[OFF_AP_TANK_RECORD_BITS] = other | TANK_BIT
        self.assertEqual(suppressed_client()._detect(FakeCtx(), bytes(save)),
                         {TANK})

    def test_low_bits_of_the_tank_record_are_ignored(self) -> None:
        # The `sh` also drops the byte at 0x3A into 0x7E, and the low nibble
        # of 0x7F is whatever 0x3B's low nibble held. Neither is a tank.
        save = bytearray(SAVE_LEN)
        save[OFF_AP_TANK_RECORD] = 0xFF
        save[OFF_AP_TANK_RECORD_BITS] = 0x0F
        self.assertEqual(TANK_RECORD_MASK, 0xF0)
        self.assertEqual(suppressed_client()._detect(FakeCtx(), bytes(save)),
                         set())

    def test_nothing_is_read_from_a_record_before_it_has_been_zeroed(self) -> None:
        c = suppressed_client()
        c.records_cleared = False
        save = bytearray(SAVE_LEN)
        save[OFF_AP_CAPSULE_RECORD] = PART_BIT
        save[OFF_AP_TANK_RECORD_BITS] = TANK_BIT
        self.assertEqual(c._detect(FakeCtx(), bytes(save)), set())

    def test_an_older_disc_still_reads_the_save_bits(self) -> None:
        c = MMX6Client()
        c.grants_suppressed = False
        save = bytearray(SAVE_LEN)
        save[OFF_ARMOR_PARTS] = PART_BIT
        save[OFF_TANKS] = TANK_BIT
        save[OFF_AP_CAPSULE_RECORD] = 0xFF      # and ignores the records
        self.assertEqual(c._detect(FakeCtx(), bytes(save)), {CAPSULE, TANK})

    def test_hearts_and_the_rest_are_unaffected(self) -> None:
        save = bytearray(SAVE_LEN)
        save[OFF_HEARTS] = names.STAGE_BIT[STAGE]
        self.assertEqual(suppressed_client()._detect(FakeCtx(), bytes(save)),
                         {location_table[names.heart_location(STAGE)]})

    def test_a_record_change_breaks_the_trust_signature(self) -> None:
        # Trust needs two stable polls of everything a check reads, and the
        # records are now something a check reads.
        c = suppressed_client()
        a, b = bytearray(SAVE_LEN), bytearray(SAVE_LEN)
        b[OFF_AP_CAPSULE_RECORD] = PART_BIT
        self.assertNotEqual(c._check_signature(bytes(a)),
                            c._check_signature(bytes(b)))
        b = bytearray(SAVE_LEN)
        b[OFF_AP_TANK_RECORD_BITS] = TANK_BIT
        self.assertNotEqual(c._check_signature(bytes(a)),
                            c._check_signature(bytes(b)))

    def test_the_probe_has_three_answers(self) -> None:
        classify = MMX6Client._classify_grant_probe
        self.assertIs(classify(GRANT_PROBE_PATCHED), True)
        self.assertIs(classify(GRANT_PROBE_VANILLA), False)
        self.assertIsNone(classify(bytes(4)))
        # And the probe word is the capsule store edit itself.
        _l, where, _r, van, pat = edit("armor capsule grant, store")
        self.assertEqual(where - 0x80000000, client_module.GRANT_PROBE_ADDR)
        self.assertEqual((van, pat), (GRANT_PROBE_VANILLA, GRANT_PROBE_PATCHED))


class FakeBizHawk:
    """Enough of worlds._bizhawk to run game_watcher against a RAM image."""

    class RequestFailedError(Exception):
        pass

    def __init__(self) -> None:
        self.ram = bytearray(0x200000)
        self.writes: list = []

    async def read(self, _ctx, requests):
        return [bytes(self.ram[addr:addr + length])
                for addr, length, _domain in requests]

    async def write(self, _ctx, writes):
        for addr, data, _domain in writes:
            self.writes.append((addr, bytes(data)))
            self.ram[addr:addr + len(data)] = bytes(data)


class WatcherCtx(FakeCtx):
    def __init__(self) -> None:
        super().__init__()
        self.server = object()
        self.slot = 1
        self.bizhawk_ctx = object()
        self.team = 0
        self.stored_data: dict = {}
        self.notified: set = set()
        self.sent: list = []

    def set_notify(self, *keys) -> None:
        for key in keys:
            self.stored_data.setdefault(key, None)

    async def send_msgs(self, msgs) -> None:
        self.sent.extend(msgs)


class TestRecordZeroing(unittest.TestCase):
    """Stale records must never become checks, and the title screen resets."""

    def setUp(self) -> None:
        self.fake = FakeBizHawk()
        self.real = client_module.bizhawk
        client_module.bizhawk = self.fake
        self.client = MMX6Client()
        self.client.ap_patched = True
        self.client.grants_suppressed = True
        self.ctx = WatcherCtx()
        start, _n = RECORD_SPAN
        self.record = SAVE_BASE + start

    def tearDown(self) -> None:
        client_module.bizhawk = self.real

    def poll(self, screen: int) -> None:
        self.fake.ram[SAVE_BASE + OFF_SCREEN] = screen
        asyncio.run(self.client.game_watcher(self.ctx))

    def test_first_sight_zeroes_a_stale_record_and_sends_nothing(self) -> None:
        self.fake.ram[self.record] = PART_BIT            # left by another save
        self.fake.ram[self.record + 3] = TANK_BIT
        self.poll(client_module.SCREEN_INGAME)
        self.assertEqual(bytes(self.fake.ram[self.record:self.record + 4]),
                         bytes(4))
        self.assertTrue(self.client.records_cleared)
        self.assertEqual([m for m in self.ctx.sent
                          if m.get("cmd") == "LocationChecks"], [])

    def test_first_sight_of_clean_records_writes_nothing(self) -> None:
        self.poll(client_module.SCREEN_INGAME)
        self.assertTrue(self.client.records_cleared)
        self.assertEqual([w for w in self.fake.writes
                          if w[0] == self.record], [])

    def test_the_title_screen_zeroes_records_again(self) -> None:
        self.poll(client_module.SCREEN_INGAME)             # session start
        self.fake.ram[self.record] = PART_BIT              # a later touch...
        self.poll(SCREEN_GAME_START)                       # ...then to title
        self.assertEqual(bytes(self.fake.ram[self.record:self.record + 4]),
                         bytes(4))

    def test_in_game_records_are_left_alone_after_first_sight(self) -> None:
        self.poll(client_module.SCREEN_INGAME)
        self.fake.ram[self.record] = PART_BIT
        self.poll(client_module.SCREEN_INGAME)
        self.assertEqual(self.fake.ram[self.record], PART_BIT)

    def test_an_older_disc_never_touches_the_block(self) -> None:
        self.client.grants_suppressed = False
        self.fake.ram[self.record] = 0xFF
        self.poll(SCREEN_GAME_START)
        self.assertEqual(self.fake.ram[self.record], 0xFF)
