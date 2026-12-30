"""Regression tests for the bugs found in the v0.1.0 test release.

Each test here corresponds to a failure a tester actually hit. They are
written to FAIL against v0.1.0 and pass after the fixes.
"""
import hashlib
import json
import logging
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import worlds._bizhawk as bizhawk
from NetUtils import ClientStatus
from worlds.LauncherComponents import components

from .. import client as mmx5_client
from ..client import MMX5Client
from ..locations import location_table
from .. import names


class FakeContext:
    """Minimal stand-in for BizHawkClientContext."""

    def __init__(self) -> None:
        self.server = object()
        self.slot = 1
        self.bizhawk_ctx = object()
        self.checked_locations = set()
        self.slot_data = {"goal": 0, "boss_difficulty": 1}
        self.seed_name = "TESTSEED"
        self.auth = "Player1"
        self.items_received = []
        self.item_names = SimpleNamespace(lookup_in_game=lambda code: "")
        self.sent_msgs = []
        self.writes = []
        # Guard lists passed to guarded_write, one entry per guarded batch.
        # A guard is what makes a read-modify-write safe against the emulator
        # moving underneath it, so "did this batch guard on X" is a real
        # assertion, not plumbing.
        self.write_guards = []
        # ---- DeathLink surface ----
        # The client calls these on ctx directly; CommonContext provides
        # them in the real thing.
        self.player_names = {1: 'Player1'}
        self.tags = set()
        self.last_death_link = 0.0
        self.deaths_sent = []

    async def send_msgs(self, msgs) -> None:
        self.sent_msgs.extend(msgs)

    async def update_death_link(self, enabled: bool) -> None:
        if enabled:
            self.tags.add('DeathLink')
        else:
            self.tags.discard('DeathLink')

    async def send_death(self, death_text: str = '') -> None:
        self.last_death_link = time.time()
        self.deaths_sent.append(death_text)

    def tank_writes(self):
        """Values written to the tank-ownership byte, in order."""
        addr = mmx5_client.SAVE_BASE + mmx5_client.OFF_TANKS
        return [w[1][0] for w in self.writes if w[0] == addr]

    def live_weapon_writes(self):
        """Values written to the volatile in-stage weapons bitfield."""
        return [w[1][0] for w in self.writes
                if w[0] == mmx5_client.LIVE_WEAPONS_ADDR]

    def dispatch_writes(self):
        """{kind: word} last written to the collect dispatch table."""
        out = {}
        for addr, data, _dom in self.writes:
            kind = (addr - mmx5_client.DISPATCH_TABLE_ADDR) // 4
            if addr >= mmx5_client.DISPATCH_TABLE_ADDR and \
                    kind in mmx5_client.CONSUMABLE_KINDS and \
                    (addr - mmx5_client.DISPATCH_TABLE_ADDR) % 4 == 0:
                out[kind] = int.from_bytes(bytes(data), "little")
        return out

    def checked_location_ids(self) -> set:
        ids = set()
        for msg in self.sent_msgs:
            if msg.get("cmd") == "LocationChecks":
                ids.update(msg["locations"])
        return ids


def seed_edits_for(**overrides) -> list:
    """Run patch_rom against a fake world and return its seed edits.

    ONE builder for every test that needs this. Two classes previously rolled
    their own, and both broke the moment a new option was added, because
    patch_rom reads options they had never heard of. Defaults live here so a
    new option needs updating in exactly one place."""
    import random as _random

    from .. import Rom
    from ..options import (ExitStageAnytime, Goal, HeartTankValue, LaunchOdds,
                           PickupSanity, StageMusic, StartingHp, TextSkip,
                           WaterStageSpeed, WeaponDamage, BossDamage)

    opts = {"goal": Goal(Goal.option_sigma),
            "launch_odds": LaunchOdds(LaunchOdds.option_deterministic),
            "text_skip": TextSkip(0),
            "pickupsanity": PickupSanity(0),
            "exit_stage_anytime": ExitStageAnytime(0),
            "water_stage_speed": WaterStageSpeed(0),
            "weapon_damage": WeaponDamage(0),
            "boss_damage": BossDamage(0),
            "stage_music": StageMusic(0),
            # Vanilla by default: at 32 the life-bar hook is not emitted, so
            # the disc stays byte-identical and no existing assertion moves.
            "starting_hp": StartingHp(32),
            "heart_tank_value": HeartTankValue(2)}
    for key, value in overrides.items():
        cls = {"goal": Goal, "launch_odds": LaunchOdds, "text_skip": TextSkip,
               "pickupsanity": PickupSanity,
               "starting_hp": StartingHp, "heart_tank_value": HeartTankValue,
               "exit_stage_anytime": ExitStageAnytime,
               "water_stage_speed": WaterStageSpeed,
               "weapon_damage": WeaponDamage,
               "boss_damage": BossDamage,
               "stage_music": StageMusic}[key]
        opts[key] = cls(value)

    # patch_rom resolves the cosmetic colours into the patch too, so the stub
    # needs them to exist. Always vanilla here: no palette produces a seed
    # edit - they are applied by content search when the patch is opened - so
    # they cannot affect anything this helper is used to assert.
    from ..options import (FalconPalette, GaeaPalette, UltimatePalette,
                           XPalette, ZeroPalette)
    for name, cls in (("x", XPalette), ("zero", ZeroPalette),
                      ("falcon", FalconPalette), ("gaea", GaeaPalette),
                      ("ultimate", UltimatePalette)):
        opts.setdefault(f"{name}_palette", cls(0))

    captured = {}

    class FakePatch:
        @staticmethod
        def write_file(name, data):
            captured[name] = data

    # Seeded on purpose: a rolled option (weapon_damage) must produce the same
    # disc for the same seed, and a test that re-rolls each call cannot check
    # that.
    world = SimpleNamespace(options=SimpleNamespace(**opts),
                            random=_random.Random(12345))
    Rom.patch_rom(world, FakePatch())
    return json.loads(captured["seed_edits.json"].decode("utf-8"))


# The stamp FakeContext's seed/slot hashes to - what a save this seed has
# already adopted carries.
TEST_SEED_STAMP = MMX5Client._seed_stamp(
    SimpleNamespace(seed_name="TESTSEED", auth="Player1"))


def make_save(max_hp: int, intro: int = 0, weapons: int = 0, hearts: int = 0,
              tanks: int = 0, stamp: int | None = None,
              lives: int = 2) -> bytes:
    """`stamp` defaults to TEST_SEED_STAMP - the faithful state of any save
    the client has seen before, since adoption happens at the first trusted
    poll. Pass `stamp=0` to model a save AP has never touched (the A3b hold
    is exactly about those - see test_save_trust.py)."""
    save = bytearray(mmx5_client.SAVE_LEN)
    save[mmx5_client.OFF_MAX_HP_X] = max_hp
    save[mmx5_client.OFF_INTRO] = intro
    save[mmx5_client.OFF_WEAPONS] = weapons
    save[mmx5_client.OFF_HEARTS] = hearts
    save[mmx5_client.OFF_TANKS] = tanks
    save[mmx5_client.OFF_STAMP] = TEST_SEED_STAMP if stamp is None else stamp
    save[mmx5_client.OFF_LIVES] = lives
    return bytes(save)


async def run_watcher(save: bytes, mode: int = 0x0A, stage_id: int = 0,
                      client: MMX5Client | None = None,
                      ctx: FakeContext | None = None,
                      ring2: bytes | None = None,
                      hub_resident: bool = False,
                      slot_table: bytes | None = None,
                      patch_probe: bytes | None = None,
                      stub_probe: bytes | None = None,
                      live_weapons: int = 0,
                      rush_hp: int = 0,
                      rush_table: int | None = None,
                      rush_fp: bytes | None = None,
                      player_hp: int = 0x20,
                      player_state: int = 1,
                      player_sub_state: int = 0x02,
                      player_x: int = 0,
                      player_y: int = 0,
                      hub_screen: int = mmx5_client.STAGE_SELECT_SCREEN,
                      hub_phase: int = mmx5_client.STAGE_SELECT_PHASE,
                      settled: bool = True) -> FakeContext:
    """`hub_resident` makes the stage-select slot table's instruction anchor
    read as present, so the stage-unlock writer engages; `slot_table` seeds what
    that table currently holds (defaults to the vanilla ids).

    `hub_screen`/`hub_phase` are 0x800D1C01/0x800D1C02, and default to the
    stage-select cursor - what `hub_resident=True` has always meant here. The
    hub overlay stays resident well past that screen, though, so pass them
    explicitly to model a player who has confirmed a stage and is on the way
    into it.

    `patch_probe` overrides the AP-patch probe reply. It defaults to PATCHED,
    which is what normal play looks like - but that default also meant no test
    could reach the unpatched-disc path, and a real bug lived there unnoticed
    until a tester hit it (see test_unpatched_disc.py). `stub_probe` is the
    same override for the pickup-stub probe (default STUBBED), added so the
    stub-absent fallback path is not structurally untestable the way the
    unpatched path was.

    `settled=True` (the default) pre-seeds the full trust state - the
    check-stability signature, the previous-poll-was-gameplay flag and the
    0x0A gameplay anchor - so a single cycle behaves like a client that has
    already been polling in gameplay, which is what the real one does and what
    almost every test here means to simulate. Pass `settled=False` to exercise
    the connect/entry path, where the save is deliberately NOT believed until
    its bytes repeat across two gameplay polls."""
    ctx = ctx or FakeContext()
    client = client or MMX5Client()
    ring = bytes(mmx5_client.RING_SLOTS * 4)
    ring2 = ring2 or bytes(mmx5_client.RING2_SLOTS * 8)
    # The mode read covers 0x0D1C00..0x0D1C0F: mode at +0, stage id at +0x0C.
    mode_block = bytearray(0x10)
    mode_block[0] = mode
    mode_block[0x01] = hub_screen
    mode_block[0x02] = hub_phase
    mode_block[0x0C] = stage_id

    # Dispatch on the requested ADDRESS, not the request count - the main
    # cycle and the probe read are both three-wide, so counting would confuse
    # them (and silently did, until a tank test caught it).
    PROBE_REPLY = {
        mmx5_client.PATCH_PROBE_ADDR: (patch_probe if patch_probe is not None
                                       else mmx5_client.PATCH_PROBE_PATCHED),
        mmx5_client.STUB_PROBE_ADDR: (stub_probe if stub_probe is not None
                                      else mmx5_client.STUB_PROBE_STUBBED),
        mmx5_client.TANK_FIX_PROBE_ADDR: (
            mmx5_client.TANK_FIX_PATCHED if getattr(client, "tank_fix_present", None)
            else mmx5_client.TANK_FIX_VANILLA),
        mmx5_client.RING2_PROBE_ADDR: (
            mmx5_client.RING2_PROBE_STUBBED if getattr(client, "ring2_present", None)
            else mmx5_client.RING2_PROBE_VANILLA),
        # The pickupsanity stub's own first word is the authority on whether
        # this is a pickupsanity disc; the dispatch entry above only separates
        # a loaded vanilla EXE from boot. Both have to agree here or the
        # classifier correctly reports "retry".
        mmx5_client.RING2_STUB_PROBE_ADDR: (
            mmx5_client.RING2_STUB_WORD if getattr(client, "ring2_present", None)
            else b"\x00\x00\x00\x00"),
        # v3 discs carry the CHECKED_TABLE the stub walks. Off unless a test
        # opts in, so every existing test keeps modelling a v2 disc and the
        # whole-stage dispatch toggle stays under test.
        mmx5_client.RING2_TABLE_PROBE_ADDR: (
            mmx5_client.RING2_TABLE_PROBE_WORD
            if getattr(client, "checked_table_present", False)
            else bytes(4)),
        # Live weapons byte: zero unless a test seeds it, which models the
        # game having just rebuilt it at stage load.
        mmx5_client.LIVE_WEAPONS_ADDR: bytes([live_weapons]),
        mmx5_client.SLOT_TABLE_ANCHOR_ADDR: (
            mmx5_client.SLOT_TABLE_ANCHOR if hub_resident else b"\x00\x00\x00\x00"),
        mmx5_client.SLOT_TABLE_ADDR: (
            slot_table if slot_table is not None
            else bytes(mmx5_client.SLOT_TO_STAGE)),
        # Screen/phase/stage id, re-read inside _stage_unlocks_apply. Sliced
        # out of the same block the main cycle reads, so a test cannot set the
        # two to disagree.
        mmx5_client.HUB_STATE_ADDR: bytes(
            mode_block[0x01:0x01 + mmx5_client.HUB_STATE_LEN]),
    }

    async def fake_read(_ctx, requests):
        if requests[0][0] == 0x0D1C00:
            # The main cycle read: mode block, save struct, both rings, then
            # the rush-watcher trio (boss HP, module fingerprint, player HP).
            # `rush_fp` defaults to zeros = no recognizable boss module,
            # `player_hp` to a healthy value so the alive-gate is neutral in
            # tests that are not about it.
            # Object slot 0: attack-table pointer at +0x58 then HP at +0x5C.
            # `rush_table=None` means "whatever boss the fingerprint names",
            # i.e. a REAL fight - so tests written before the identity check
            # keep exercising the guard they were written for. Pass an
            # explicit value (0, or another boss's table) to model the slot
            # holding something that is not this boss.
            if rush_table is None:
                fp_bytes = bytes(rush_fp) if rush_fp is not None \
                    else bytes(mmx5_client.RUSH_FP_LEN)
                named = mmx5_client.RUSH_FP_TO_STAGE.get(
                    hashlib.sha256(fp_bytes).hexdigest())
                slot_table = mmx5_client.RUSH_BOSS_ATTACK_TABLE.get(named, 0)
            else:
                slot_table = rush_table
            return [bytes(mode_block), save, ring, ring2,
                    slot_table.to_bytes(4, "little") + bytes([rush_hp]) + b"\x00\x00\x00",
                    rush_fp if rush_fp is not None
                    else bytes(mmx5_client.RUSH_FP_LEN),
                    bytes([player_hp]),
                    # player x/y block (0x09A0AA..): x s16 at +0, y at +4
                    (player_x.to_bytes(2, "little", signed=True) + b"\x00\x00"
                     + player_y.to_bytes(2, "little", signed=True) + b"\x00\x00"),
                    # player +0x04/+0x05: top-level state then sub-state.
                    # Default 1 = the normal alive tick, so every test
                    # written before DeathLink models a living player.
                    bytes([player_state, player_sub_state])]
        return [PROBE_REPLY.get(r[0], b"\x00\x00\x00\x00") for r in requests]

    async def fake_write(_ctx, writes, *args, **_kwargs):
        ctx.writes.extend(writes)
        if args:                      # guarded_write's guard list
            ctx.write_guards.append(args[0])
        return True

    if settled:
        # Stand in for the previous polls: same bytes (stable), taken in
        # gameplay (prev-poll flag), with a trusted 0x0A already seen this
        # session (the anchor 0x0C trust requires). Without these a one-cycle
        # test can never trust the save.
        client.last_check_sig = (save[mmx5_client.OFF_INTRO], save[mmx5_client.OFF_WEAPONS],
                                 save[mmx5_client.OFF_HEARTS], save[mmx5_client.OFF_TANKS],
                                 save[mmx5_client.OFF_ARMOR])
        client.last_in_gameplay = True
        client.gameplay_anchored = True

    with mock.patch.object(bizhawk, "read", fake_read), \
            mock.patch.object(bizhawk, "write", fake_write), \
            mock.patch.object(bizhawk, "guarded_write", fake_write):
        await client.game_watcher(ctx)
    return ctx


class TestCheckDetectionGating(unittest.IsolatedAsyncioTestCase):
    """A tester got a phantom "Intro Stage - Clear" while the save-struct gate
    was logging False (max HP 0x00) - checks were being derived from stale RAM
    left over from a previous session, before any save was resident."""

    async def test_no_checks_from_unloaded_save_struct(self) -> None:
        # Max HP 0x00 => struct not resident. The other bytes are stale
        # garbage that happens to look like real progress.
        ctx = await run_watcher(make_save(max_hp=0x00, intro=0x05))
        self.assertEqual(ctx.checked_location_ids(), set(),
                         "checks were sent from a save struct that is not resident")

    async def test_stale_weapon_byte_cannot_fire_boss_checks(self) -> None:
        # The dangerous case: stale 0xFF in the weapons byte would have
        # falsely completed all 8 bosses plus their DNA locations.
        ctx = await run_watcher(make_save(max_hp=0x00, intro=0xFF, weapons=0xFF, hearts=0xFF))
        self.assertEqual(ctx.checked_location_ids(), set(),
                         "stale RAM falsely completed boss/DNA/heart checks")

    async def test_checks_still_sent_from_a_resident_save(self) -> None:
        # The fix must not break real detection: a loaded save reads sane.
        ctx = await run_watcher(make_save(max_hp=0x20, intro=0x01))
        self.assertIn(location_table[names.INTRO_CLEAR], ctx.checked_location_ids(),
                      "intro check was not sent from a valid save")

    async def test_boss_checks_from_a_resident_save(self) -> None:
        # One kill sends THREE checks - boss, DNA reward, DNA Part - all keyed
        # on the weapon bit alone. The reward prompt needs boss level 4+ and the
        # Part needs level 8+, so anything keyed on those would go missable on
        # an early kill or a `relaxed` seed. Hunter Rank feeds that same level
        # (SA +2 / GA +4 / PA +8), which is why it cannot gate a check either.
        ctx = await run_watcher(make_save(max_hp=0x20, weapons=0x01))
        sent = ctx.checked_location_ids()
        stage = next(s for s, w in names.BOSS_WEAPON.items()
                     if w == mmx5_client.WEAPON_BITS[0])
        self.assertIn(location_table[names.boss_location(stage)], sent)
        self.assertIn(location_table[names.dna_location(stage)], sent)
        self.assertIn(location_table[names.dna_part_location(stage)], sent,
                      "the level-8+ Part check did not ride the boss kill")


class TestTrainingMode(unittest.IsolatedAsyncioTestCase):
    """Training mode builds a pseudo-save in the same struct. Byte values here
    are taken from a live capture (Scripts/mmx5_act_log.txt, 2026-08-03):
    selecting Training wrote ACT=0x0A and max HP=0x20 in one frame, which
    satisfied the 0.1.1 residency gate and sent a phantom Intro Clear."""

    async def test_no_checks_in_training_mode(self) -> None:
        ctx = await run_watcher(make_save(max_hp=0x20, intro=0x0A))
        self.assertEqual(ctx.checked_location_ids(), set(),
                         "training mode sent checks into a real seed")

    async def test_real_save_still_sends_intro(self) -> None:
        # The same capture read ACT=0x02 / maxhp=0x2E / kills=0x23 off a
        # genuine mid-game save. That must keep working.
        ctx = await run_watcher(make_save(max_hp=0x2E, intro=0x02, weapons=0x23))
        self.assertIn(location_table[names.INTRO_CLEAR], ctx.checked_location_ids(),
                      "a real campaign save stopped sending the intro check")

    async def test_fresh_post_intro_save_still_sends_intro(self) -> None:
        # The tightest case: just after the intro, a real save looks like
        # training except for the ACT value (1 vs 0x0A) - kills are 0 in both.
        ctx = await run_watcher(make_save(max_hp=0x20, intro=0x01))
        self.assertIn(location_table[names.INTRO_CLEAR], ctx.checked_location_ids(),
                      "training detection swallowed a legitimate intro check")

    async def test_training_act_with_progress_is_not_treated_as_training(self) -> None:
        # Guard on the belt-and-braces term: if some late-game state ever did
        # reach ACT 0x0A, a save carrying real kills must NOT be suppressed.
        ctx = await run_watcher(make_save(max_hp=0x2E, intro=0x0A, weapons=0x23))
        self.assertIn(location_table[names.INTRO_CLEAR], ctx.checked_location_ids(),
                      "a save with real progress was misread as training")


class TestTankPickupProtection(unittest.IsolatedAsyncioTestCase):
    """A tank you already own is deleted by the item init one frame after it
    spawns (live capture 2026-08-03: owned Sub-Tank lived 2 frames, an un-owned
    Heart Tank 47). The client grants tanks by setting exactly those ownership
    bits, so receiving a tank destroyed the pickup that IS its check - making
    the location permanently uncollectable, and it can hold progression.

    On a disc carrying the fix none of this is needed. On an older disc the
    client withholds the one bit while the player stands in that stage."""

    GRIZZLY_ID = 1          # STAGE_ID_TO_NAME[1] == Grizzly Slash
    SUB1 = 0x10             # its tank bit

    async def _run(self, tank_fix: bool, stage_id: int, tanks: int,
                   checked=()) -> FakeContext:
        client = MMX5Client()
        client.ap_patched = True
        client.stub_present = True
        client.tank_fix_present = tank_fix
        ctx = FakeContext()
        ctx.checked_locations = set(checked)
        return await run_watcher(make_save(max_hp=0x20, tanks=tanks),
                                 stage_id=stage_id, client=client, ctx=ctx)

    async def test_bit_withheld_in_the_stage_that_owns_an_unchecked_tank(self) -> None:
        ctx = await self._run(tank_fix=False, stage_id=self.GRIZZLY_ID, tanks=self.SUB1)
        self.assertIn(0x00, ctx.tank_writes(),
                      "tank bit was not cleared, so the pickup will be deleted")

    async def test_not_withheld_once_the_location_is_checked(self) -> None:
        checked = {location_table[names.tank_location(names.GRIZZLY)]}
        ctx = await self._run(tank_fix=False, stage_id=self.GRIZZLY_ID,
                              tanks=self.SUB1, checked=checked)
        self.assertNotIn(0x00, ctx.tank_writes(),
                         "tank was withheld even though its check is already collected")

    async def test_not_withheld_in_a_different_stage(self) -> None:
        ctx = await self._run(tank_fix=False, stage_id=3, tanks=self.SUB1)
        self.assertNotIn(0x00, ctx.tank_writes(),
                         "tank withheld in a stage that does not own that pickup")

    async def test_patched_disc_never_withholds(self) -> None:
        # The whole point of the probe: on a fixed disc, withholding a tank
        # would be a pure downgrade for no benefit.
        ctx = await self._run(tank_fix=True, stage_id=self.GRIZZLY_ID, tanks=self.SUB1)
        self.assertNotIn(0x00, ctx.tank_writes(),
                         "patched disc should never withhold a tank")


class TestTankFixProbe(unittest.TestCase):
    def test_probe_words_match_the_disc_patch(self) -> None:
        from .. import disc
        patched = dict((a, p) for a, p, _r in disc.BASE_EDITS)
        addr = 0x80000000 + mmx5_client.TANK_FIX_PROBE_ADDR
        self.assertIn(addr, patched,
                      "client probes an address the disc patch does not touch")
        self.assertEqual(patched[addr], mmx5_client.TANK_FIX_PATCHED,
                         "probe's 'patched' word disagrees with what disc.py writes")

    def test_all_three_tank_masks_are_zeroed(self) -> None:
        from .. import disc
        patched = dict((a, p) for a, p, _r in disc.BASE_EDITS)
        for addr, why in ((0x80053804, "sub-tanks"), (0x80053838, "W-Tank"),
                          (0x80053848, "EX-Tank")):
            self.assertIn(addr, patched, f"{why} ownership mask not patched")
            word = int.from_bytes(patched[addr], "little")
            self.assertEqual(word & 0xFFFF, 0,
                             f"{why} mask immediate is not zero: {word:08X}")


class TestCapsuleArmorProtection(unittest.IsolatedAsyncioTestCase):
    """Owning the armor part a capsule grants can hide the vanilla route to
    that capsule. Live-proven 2026-08-03 in Squid Adler: with 0x1CA1 = 00 the
    jet-bike energy balls gating the capsule are present; granting Falcon Head
    (0x01) and re-entering makes them vanish, so the check is uncollectable."""

    SQUID_ID = 5            # STAGE_ID_TO_NAME[5] == Squid Adler
    FALCON_HEAD = 0x01

    async def _run(self, stage_id: int, armor: int, checked=()) -> FakeContext:
        client = MMX5Client()
        client.ap_patched = True
        client.stub_present = True
        client.tank_fix_present = True
        ctx = FakeContext()
        ctx.checked_locations = set(checked)
        save = bytearray(make_save(max_hp=0x20))
        save[mmx5_client.OFF_ARMOR] = armor
        return await run_watcher(bytes(save), stage_id=stage_id,
                                 client=client, ctx=ctx)

    def _armor_writes(self, ctx):
        addr = mmx5_client.SAVE_BASE + mmx5_client.OFF_ARMOR
        return [w[1][0] for w in ctx.writes if w[0] == addr]

    async def test_part_withheld_in_the_stage_its_capsule_belongs_to(self) -> None:
        ctx = await self._run(self.SQUID_ID, self.FALCON_HEAD)
        self.assertIn(0x00, self._armor_writes(ctx),
                      "Falcon Head not withheld - the capsule route stays hidden")

    async def test_not_withheld_once_the_capsule_is_checked(self) -> None:
        # A checked location is a FINISHED location: its item was dispatched
        # and re-checking it is a no-op, whether the player opened the capsule
        # or AP's auto-collect banked it when another slot goaled (see
        # `_armor_bit_to_withhold`). So there is nothing left to protect and
        # the player should have their part back.
        checked = {location_table[names.capsule_location(names.KRAKEN)]}
        ctx = await self._run(self.SQUID_ID, self.FALCON_HEAD, checked=checked)
        self.assertNotIn(0x00, self._armor_writes(ctx),
                         "armor withheld even though the capsule is already collected")

    async def test_not_withheld_in_other_stages(self) -> None:
        ctx = await self._run(1, self.FALCON_HEAD)     # Grizzly Slash
        self.assertNotIn(0x00, self._armor_writes(ctx),
                         "armor withheld in a stage whose capsule does not grant it")

    async def test_other_parts_are_left_alone(self) -> None:
        # Only the one bit may be cleared: stripping armor a player needs to
        # REACH a capsule would be worse than the bug being fixed.
        ctx = await self._run(self.SQUID_ID, 0xFF)
        for value in self._armor_writes(ctx):
            self.assertEqual(value, 0xFF & ~self.FALCON_HEAD,
                             f"withheld more than Falcon Head: {value:02X}")

    async def _resume(self, client, stage_id, armor, checked=()):
        """Another poll on the SAME client - a later stage or a later state."""
        ctx = FakeContext()
        ctx.checked_locations = set(checked)
        save = bytearray(make_save(max_hp=0x20))
        save[mmx5_client.OFF_ARMOR] = armor
        return await run_watcher(bytes(save), stage_id=stage_id,
                                 client=client, ctx=ctx)

    async def test_the_withheld_bit_is_put_back_on_leaving_the_stage(self) -> None:
        # THE DEFECT that made standing down look dangerous: nothing restored
        # the bit. The only other write to OFF_ARMOR is the grant merge, which
        # sits under `processed < total`, so the part stayed missing until the
        # player's next item - and an in-game save in that window persisted a
        # card without it.
        client = MMX5Client()
        client.ap_patched = True
        client.stub_present = True
        client.tank_fix_present = True
        await self._resume(client, self.SQUID_ID, self.FALCON_HEAD)
        self.assertEqual(client.armor_withheld, self.FALCON_HEAD,
                         "client did not record which bit it withheld")
        ctx = await self._resume(client, 1, 0x00)      # Grizzly Slash, bit gone
        self.assertIn(self.FALCON_HEAD, self._armor_writes(ctx),
                      "Falcon Head never restored after leaving Squid Adler")
        self.assertEqual(client.armor_withheld, 0)

    async def test_the_bit_is_put_back_when_the_capsule_check_lands(self) -> None:
        # Same restore, the other way the withhold ends: the player opens the
        # capsule (or auto-collect banks it) without leaving the stage.
        client = MMX5Client()
        client.ap_patched = True
        client.stub_present = True
        client.tank_fix_present = True
        await self._resume(client, self.SQUID_ID, self.FALCON_HEAD)
        checked = {location_table[names.capsule_location(names.KRAKEN)]}
        ctx = await self._resume(client, self.SQUID_ID, 0x00, checked=checked)
        self.assertIn(self.FALCON_HEAD, self._armor_writes(ctx),
                      "Falcon Head still held after its capsule check landed")

    async def test_the_setflags_pin_does_not_survive_the_stage_visit(self) -> None:
        # Pinned once per CLIENT RUN, a revisit forced 0x1C4A back to a value
        # captured before the player had finished another armor set. The pin
        # is per-visit insurance, so it has to be dropped with the withhold.
        client = MMX5Client()
        client.ap_patched = True
        client.stub_present = True
        client.tank_fix_present = True
        await self._resume(client, self.SQUID_ID, self.FALCON_HEAD)
        self.assertIsNotNone(client.armor_setflags_pin)
        await self._resume(client, 1, 0x00)            # left for Grizzly Slash
        self.assertIsNone(client.armor_setflags_pin,
                          "stale set-completion pin carried into the next visit")

    async def test_a_bit_we_never_withheld_is_never_granted(self) -> None:
        # The restore must not become a second grant path: it may only put
        # back what this client itself cleared, or a rewound save would be
        # handed armor the player does not own.
        client = MMX5Client()
        client.ap_patched = True
        client.stub_present = True
        client.tank_fix_present = True
        ctx = await self._resume(client, 1, 0x00)      # never withheld anything
        self.assertEqual(self._armor_writes(ctx), [],
                         "restore wrote armor without ever having withheld it")


class TestConnectBanner(unittest.IsolatedAsyncioTestCase):
    """A bug report arrives as a client log, so the log has to say which
    apworld and which options produced it. Until 0.7.2 it named only the
    LAUNCHER's AP version, and "were they on 0.7.0 or 0.7.1?" had to be
    inferred from behaviour - which cost a detour on the 2026-09-11 report."""

    async def _run(self):
        client = MMX5Client()
        client.ap_patched = True
        client.stub_present = True
        client.tank_fix_present = True
        ctx = FakeContext()
        ctx.slot_data = {"goal": 0, "boss_difficulty": 1, "pickupsanity": 1}
        with self.assertLogs("Client", level="INFO") as captured:
            await run_watcher(make_save(max_hp=0x20), client=client, ctx=ctx)
        return client, ctx, "\n".join(captured.output)

    async def test_the_banner_names_the_world_version(self) -> None:
        from worlds.AutoWorld import AutoWorldRegister
        expected = ".".join(
            str(part) for part
            in AutoWorldRegister.world_types["Mega Man X5"].world_version)
        _client, _ctx, log = await self._run()
        self.assertIn(f"apworld {expected}", log)

    async def test_the_banner_names_the_seed_and_slot(self) -> None:
        _client, _ctx, log = await self._run()
        self.assertIn("seed TESTSEED", log)
        self.assertIn("slot Player1", log)

    async def test_the_banner_carries_the_slot_data(self) -> None:
        # Every one of these changes what the client does; asking the player
        # to dig their YAML out afterwards is a round trip the log can skip.
        _client, _ctx, log = await self._run()
        self.assertIn("'pickupsanity': 1", log)

    async def test_the_banner_is_logged_once(self) -> None:
        client, ctx, log = await self._run()
        self.assertEqual(log.count("apworld"), 1)
        self.assertTrue(client.banner_logged)
        ctx2 = FakeContext()
        await run_watcher(make_save(max_hp=0x20), client=client, ctx=ctx2)
        self.assertNotIn("apworld", "".join(str(m) for m in ctx2.sent_msgs))

    async def test_a_missing_world_registration_does_not_break_the_connect(self) -> None:
        # The banner is diagnostics. It must never be the thing that stops a
        # player connecting.
        client = MMX5Client()
        client.ap_patched = True
        client.stub_present = True
        client.tank_fix_present = True
        ctx = FakeContext()
        with mock.patch.object(MMX5Client, "game", "Not A Registered Game"):
            with self.assertLogs("Client", level="INFO") as captured:
                await run_watcher(make_save(max_hp=0x20), client=client, ctx=ctx)
        self.assertIn("apworld unknown", "\n".join(captured.output))


class TestHubStatusReport(unittest.IsolatedAsyncioTestCase):
    """Launcher parts have no in-game display at all - they are AP-only items
    with no vanilla storage, and the game's launch menu shows a percentage
    rather than a count - so the only way to know how many you hold was to
    scroll the client log back through the whole run's item messages."""

    @staticmethod
    def _ctx(enigma: int = 0, shuttle: int = 0, stages: int = 0,
             stage_unlocks: int = 0) -> FakeContext:
        from ..items import item_table
        code_of = {n: d.code for n, d in item_table.items()}
        id_to_name = {d.code: n for n, d in item_table.items()}
        ctx = FakeContext()
        ctx.slot_data = {"goal": 0, "boss_difficulty": 1,
                         "stage_unlocks": stage_unlocks}
        ctx.items_received = (
            [SimpleNamespace(item=code_of[names.ENIGMA_PART])] * enigma
            + [SimpleNamespace(item=code_of[names.SHUTTLE_PART])] * shuttle
            + [SimpleNamespace(item=code_of[names.access_item(s)])
               for s in names.STAGES[:stages]])
        ctx.item_names = SimpleNamespace(lookup_in_game=lambda c: id_to_name[c])
        return ctx

    @staticmethod
    def _client() -> MMX5Client:
        client = MMX5Client()
        client.ap_patched = True
        client.stub_present = True
        client.tank_fix_present = True
        return client

    async def _hub(self, client, ctx, mode: int = mmx5_client.HUB_MODE) -> str:
        with self.assertLogs("Client", level="INFO") as captured:
            # A no-op INFO line so assertLogs never fails for want of records
            # on the cases that are SUPPOSED to stay quiet.
            logging.getLogger("Client").info("marker")
            await run_watcher(make_save(max_hp=0x20), mode=mode,
                              client=client, ctx=ctx)
        return "\n".join(captured.output)

    async def test_the_line_names_both_part_counts(self) -> None:
        log = await self._hub(self._client(), self._ctx(enigma=2, shuttle=1))
        self.assertIn("Enigma Parts 2/4", log)
        self.assertIn("Shuttle Parts 1/4", log)

    async def test_the_totals_come_from_the_item_pool(self) -> None:
        # Literals here would drift silently if the pool counts ever changed.
        from ..items import item_table
        log = await self._hub(self._client(), self._ctx())
        self.assertIn(f"Enigma Parts 0/{item_table[names.ENIGMA_PART].count}", log)
        self.assertIn(f"Shuttle Parts 0/{item_table[names.SHUTTLE_PART].count}", log)

    async def test_it_does_not_fire_inside_a_stage(self) -> None:
        log = await self._hub(self._client(), self._ctx(enigma=1), mode=0x0A)
        self.assertNotIn("stage select", log)

    async def test_one_line_per_hub_visit_not_per_poll(self) -> None:
        client, ctx = self._client(), self._ctx(enigma=1)
        log = await self._hub(client, ctx)
        log += await self._hub(client, ctx)
        self.assertEqual(log.count("at stage select"), 1,
                         "the hub report repeated while the player stood still")

    async def test_leaving_the_hub_re_arms_it(self) -> None:
        client, ctx = self._client(), self._ctx(enigma=1)
        await self._hub(client, ctx)
        await self._hub(client, ctx, mode=0x0A)     # into a stage
        log = await self._hub(client, ctx)          # and back out
        self.assertIn("at stage select", log,
                      "coming back from a stage did not report again")

    async def test_the_stage_tally_is_only_printed_when_the_option_is_on(self) -> None:
        off = await self._hub(self._client(), self._ctx(stages=3))
        self.assertNotIn("stages unlocked", off)
        on = await self._hub(self._client(),
                             self._ctx(stages=3, stage_unlocks=1))
        self.assertIn("stages unlocked (3/8)", on)

    async def test_the_stage_tally_names_the_stages_held(self) -> None:
        log = await self._hub(self._client(),
                              self._ctx(stages=2, stage_unlocks=1))
        for stage in names.STAGES[:2]:
            self.assertIn(stage, log)
        self.assertNotIn(names.STAGES[7], log)

    async def test_the_launch_goal_says_when_to_launch(self) -> None:
        # The disc closes the launch prompt without a word while it is locked,
        # so this line is the only explanation the player gets.
        def ctx(enigma: int, shuttle: int, goal: int) -> FakeContext:
            made = self._ctx(enigma=enigma, shuttle=shuttle)
            made.slot_data["goal"] = goal
            return made
        launch = mmx5_client.GOAL_LAUNCH
        self.assertIn("do not launch yet",
                      await self._hub(self._client(), ctx(4, 3, launch)))
        self.assertIn("all 8 parts are in hand",
                      await self._hub(self._client(), ctx(4, 4, launch)))
        other = await self._hub(self._client(),
                                ctx(4, 3, mmx5_client.GOAL_SIGMA))
        self.assertNotIn("launch yet", other)

    async def test_the_combined_goal_names_what_is_missing(self) -> None:
        async def line(enigma: int, shuttle: int, kills: int) -> str:
            ctx = self._ctx(enigma=enigma, shuttle=shuttle)
            ctx.slot_data["goal"] = mmx5_client.GOAL_MAVERICKS_LAUNCH_SIGMA
            with self.assertLogs("Client", level="INFO") as captured:
                await run_watcher(make_save(max_hp=0x20, weapons=kills),
                                  mode=mmx5_client.HUB_MODE,
                                  client=self._client(), ctx=ctx)
            return "\n".join(captured.output)
        both = await line(4, 3, 0x7F)
        self.assertIn("all 8 parts in hand", both)
        self.assertIn("all 8 Mavericks down (7/8)", both)
        parts_only = await line(3, 4, 0xFF)
        self.assertIn("all 8 parts in hand", parts_only)
        self.assertNotIn("Mavericks down", parts_only)
        kills_only = await line(4, 4, 0x7F)
        self.assertNotIn("parts in hand", kills_only)
        self.assertIn("all 8 Mavericks down (7/8)", kills_only)
        ready = await line(4, 4, 0xFF)
        self.assertNotIn("do not launch", ready)
        self.assertIn("then defeat Sigma", ready)

    async def test_the_tally_says_so_when_nothing_is_open_yet(self) -> None:
        log = await self._hub(self._client(), self._ctx(stage_unlocks=1))
        self.assertIn("stages unlocked (0/8): none yet", log)


class TestLaunchGoal(unittest.IsolatedAsyncioTestCase):
    """The launch goal needs a successful launch AND all 8 parts, whatever the
    odds. The client has twice completed it on the success flag alone: first a
    tester held 3 of 8 parts, then `launch_odds: vanilla` skipped the part
    check entirely (it treated "a score was written" as "powered")."""

    ENIGMA_WON = 0x81
    SHUTTLE_WON = 0x90
    SHUTTLE_LOST = 0x10

    async def _run(self, enigma: int, shuttle: int, flags: int = SHUTTLE_WON,
                   odds: int = 0, stamped: bool = True) -> FakeContext:
        client = MMX5Client()
        client.ap_patched = True
        client.stub_present = True
        client.tank_fix_present = True
        ctx = FakeContext()
        ctx.slot_data = {"goal": mmx5_client.GOAL_LAUNCH, "boss_difficulty": 1,
                         "launch_odds": odds}
        parts = ([names.ENIGMA_PART] * enigma) + ([names.SHUTTLE_PART] * shuttle)
        ctx.items_received = [SimpleNamespace(item=i) for i in range(len(parts))]
        ctx.item_names = SimpleNamespace(lookup_in_game=lambda code: parts[code])
        save = bytearray(make_save(max_hp=0x20))
        save[mmx5_client.OFF_LAUNCH_FLAGS] = flags
        save[mmx5_client.OFF_STAMP] = client._seed_stamp(ctx) if stamped else 0
        return await run_watcher(bytes(save), client=client, ctx=ctx)

    def _goal_sent(self, ctx) -> bool:
        return any(m.get("cmd") == "StatusUpdate" for m in ctx.sent_msgs)

    async def test_story_launch_without_the_parts_does_not_complete(self) -> None:
        ctx = await self._run(enigma=2, shuttle=1)   # the tester's 3 of 8
        self.assertFalse(self._goal_sent(ctx),
                         "launch goal completed without collecting the 8 parts")

    async def test_launch_with_all_eight_parts_completes(self) -> None:
        ctx = await self._run(enigma=4, shuttle=4)
        self.assertTrue(self._goal_sent(ctx),
                        "launch goal did not complete with all 8 parts in hand")

    async def test_partial_set_still_not_enough(self) -> None:
        ctx = await self._run(enigma=4, shuttle=3)
        self.assertFalse(self._goal_sent(ctx),
                         "7 of 8 parts should not complete the launch goal")

    async def test_vanilla_odds_still_need_every_part(self) -> None:
        V = mmx5_client.LAUNCH_ODDS_VANILLA
        for enigma, shuttle in ((0, 0), (2, 1), (4, 3), (3, 4)):
            for flags in (self.ENIGMA_WON, self.SHUTTLE_WON):
                with self.subTest(enigma=enigma, shuttle=shuttle, flags=flags):
                    ctx = await self._run(enigma, shuttle, flags, odds=V)
                    self.assertFalse(self._goal_sent(ctx))
        self.assertTrue(self._goal_sent(
            await self._run(4, 4, self.ENIGMA_WON, odds=V)))

    async def test_spent_launches_do_not_strand_the_seed(self) -> None:
        # A disc patched before 0.7.5 launches by itself, so both attempts can
        # be gone before the parts arrive. The parts then finish the seed.
        self.assertTrue(self._goal_sent(
            await self._run(4, 4, self.SHUTTLE_LOST)))
        self.assertFalse(self._goal_sent(
            await self._run(4, 3, self.SHUTTLE_LOST)),
            "a spent launch completed the goal without every part")

    async def test_a_failed_enigma_alone_is_not_spent(self) -> None:
        # The shuttle is still there to launch.
        self.assertFalse(self._goal_sent(await self._run(4, 4, 0x01)))

    async def test_losing_the_vanilla_gamble_stays_lost(self) -> None:
        self.assertFalse(self._goal_sent(await self._run(
            4, 4, self.SHUTTLE_LOST, odds=mmx5_client.LAUNCH_ODDS_VANILLA)))

    async def test_a_spent_launch_must_be_on_our_own_save(self) -> None:
        self.assertFalse(self._goal_sent(await self._run(
            4, 4, self.SHUTTLE_LOST, stamped=False)))


class TestLauncherRegistration(unittest.TestCase):
    """v0.1.0 never registered its patch suffix, so the Launcher's Open Patch
    dialog did not list .apmmx5 and could not route the file to a handler."""

    def test_patch_suffix_declared(self) -> None:
        self.assertEqual(MMX5Client.patch_suffix, ".apmmx5")

    def test_suffix_reaches_the_bizhawk_launcher_component(self) -> None:
        bizhawk_components = [c for c in components if c.script_name == "BizHawkClient"]
        self.assertTrue(bizhawk_components, "BizHawk Client component missing")
        suffixes = bizhawk_components[0].file_identifier.suffixes
        self.assertIn(".apmmx5", suffixes,
                      "Open Patch will not offer .apmmx5 to players")

    def test_suffix_matches_the_patch_file_ending(self) -> None:
        from ..Rom import MMX5ProcedurePatch
        self.assertEqual(MMX5Client.patch_suffix, MMX5ProcedurePatch.patch_file_ending)


class TestAllMavericksGoal(unittest.IsolatedAsyncioTestCase):
    """The all_mavericks goal must not fire on an endgame the player reached
    early. Vanilla opens Zero Space when the colony situation resolves, and the
    story ladder (fn 0x800EEF14, popcount of 0x800D1C4C) offers the Enigma at 2
    kills and the shuttle at 6 - so failing both at 6 kills reaches Sigma two
    Mavericks short. Sigma does not respawn, so firing the goal there, or
    quietly doing nothing, both end the run: the first wrongly, the second
    permanently. The client holds the goal and says why."""

    @staticmethod
    def ctx_for(goal: int) -> FakeContext:
        ctx = FakeContext()
        ctx.slot_data = {"goal": goal, "boss_difficulty": 1}
        return ctx

    @staticmethod
    def goal_sent(ctx: FakeContext) -> bool:
        return any(m.get("cmd") == "StatusUpdate"
                   and m.get("status") == ClientStatus.CLIENT_GOAL
                   for m in ctx.sent_msgs)

    async def test_all_eight_then_the_ending_completes_the_goal(self) -> None:
        # The tally is taken during play and must survive into the ending,
        # where the save struct no longer reads sane.
        client = MMX5Client()
        ctx = self.ctx_for(mmx5_client.GOAL_ALL_MAVERICKS)
        await run_watcher(make_save(max_hp=0x20, weapons=0xFF), client=client, ctx=ctx)
        await run_watcher(make_save(max_hp=0x00), mode=0x10, client=client, ctx=ctx)
        self.assertTrue(self.goal_sent(ctx),
                        "goal did not fire after 8 kills - the tally did not "
                        "survive the ending, where the save reads insane")

    async def test_six_kills_does_not_complete_the_goal(self) -> None:
        client = MMX5Client()
        ctx = self.ctx_for(mmx5_client.GOAL_ALL_MAVERICKS)
        await run_watcher(make_save(max_hp=0x20, weapons=0x3F), client=client, ctx=ctx)
        await run_watcher(make_save(max_hp=0x00), mode=0x10, client=client, ctx=ctx)
        self.assertFalse(self.goal_sent(ctx),
                         "all_mavericks completed from a 6-kill endgame")

    async def test_the_sigma_goal_still_ignores_the_kill_count(self) -> None:
        # The permissive goal is unchanged: reaching the ending is the whole
        # requirement, however the player got there.
        client = MMX5Client()
        ctx = self.ctx_for(mmx5_client.GOAL_SIGMA)
        await run_watcher(make_save(max_hp=0x20, weapons=0x3F), client=client, ctx=ctx)
        await run_watcher(make_save(max_hp=0x00), mode=0x10, client=client, ctx=ctx)
        self.assertTrue(self.goal_sent(ctx),
                        "the sigma goal stopped firing on a valid ending")

    async def test_stale_ram_at_the_ending_cannot_fake_a_full_set(self) -> None:
        # Same failure shape as the phantom intro check: 0xFF in an unloaded
        # save struct scores 8. The tally only ever advances from a sane read.
        client = MMX5Client()
        ctx = self.ctx_for(mmx5_client.GOAL_ALL_MAVERICKS)
        await run_watcher(make_save(max_hp=0x00, weapons=0xFF), mode=0x10,
                          client=client, ctx=ctx)
        self.assertFalse(self.goal_sent(ctx),
                         "stale 0xFF in the weapons byte completed the goal")


class TestMavericksLaunchSigmaGoal(unittest.IsolatedAsyncioTestCase):
    """All 8 Mavericks, all 8 parts, launch, then Sigma. Asked for after a
    player finished `launch` and the seed ended at the launch, releasing their
    game with Zero Space and Sigma still to play."""

    HUB = mmx5_client.HUB_MODE

    @staticmethod
    def ctx_for(enigma: int, shuttle: int, odds: int = 0) -> FakeContext:
        ctx = FakeContext()
        ctx.slot_data = {"goal": mmx5_client.GOAL_MAVERICKS_LAUNCH_SIGMA,
                         "boss_difficulty": 1, "launch_odds": odds}
        parts = [names.ENIGMA_PART] * enigma + [names.SHUTTLE_PART] * shuttle
        ctx.items_received = [SimpleNamespace(item=i) for i in range(len(parts))]
        ctx.item_names = SimpleNamespace(lookup_in_game=lambda code: parts[code])
        return ctx

    @staticmethod
    def goals_sent(ctx: FakeContext) -> int:
        return sum(m.get("cmd") == "StatusUpdate"
                   and m.get("status") == ClientStatus.CLIENT_GOAL
                   for m in ctx.sent_msgs)

    @staticmethod
    def save(kills: int = 0xFF, flags: int = 0, act: int = 2) -> bytes:
        made = bytearray(make_save(max_hp=0x20, intro=act, weapons=kills))
        made[mmx5_client.OFF_LAUNCH_FLAGS] = flags
        return bytes(made)

    async def test_the_launch_does_not_end_the_seed_and_sigma_does(self) -> None:
        for odds, flags in ((0, 0x81), (0, 0x90),
                            (mmx5_client.LAUNCH_ODDS_VANILLA, 0x10)):
            with self.subTest(odds=odds, flags=flags):
                client, ctx = MMX5Client(), self.ctx_for(4, 4, odds)
                await run_watcher(self.save(), client=client, ctx=ctx)
                launched = self.save(flags=flags, act=mmx5_client.ENDGAME_ACT)
                await run_watcher(launched, mode=self.HUB, client=client, ctx=ctx)
                await run_watcher(launched, client=client, ctx=ctx)
                self.assertEqual(self.goals_sent(ctx), 0,
                                 "the seed ended at the launch")
                for _poll in range(3):
                    await run_watcher(make_save(max_hp=0x00), mode=0x10,
                                      client=client, ctx=ctx)
                self.assertEqual(self.goals_sent(ctx), 1)

    async def test_sigma_is_not_enough_without_the_rest(self) -> None:
        for enigma, shuttle, kills in ((4, 3, 0xFF), (3, 4, 0xFF), (0, 0, 0xFF),
                                       (4, 4, 0x7F)):
            with self.subTest(enigma=enigma, shuttle=shuttle, kills=kills):
                client, ctx = MMX5Client(), self.ctx_for(enigma, shuttle)
                await run_watcher(self.save(kills), client=client, ctx=ctx)
                await run_watcher(make_save(max_hp=0x00), mode=0x10,
                                  client=client, ctx=ctx)
                self.assertEqual(self.goals_sent(ctx), 0)

    async def test_parts_resent_during_the_credits_still_count(self) -> None:
        # A reconnect empties the item list until the server resends it.
        client, ctx = MMX5Client(), self.ctx_for(4, 4)
        await run_watcher(self.save(), client=client, ctx=ctx)
        held, ctx.items_received = ctx.items_received, []
        await run_watcher(make_save(max_hp=0x00), mode=0x10, client=client, ctx=ctx)
        self.assertEqual(self.goals_sent(ctx), 0)
        ctx.items_received = held
        await run_watcher(make_save(max_hp=0x00), mode=0x11, client=client, ctx=ctx)
        self.assertEqual(self.goals_sent(ctx), 1)

    async def test_a_reconnect_never_rewinds_zero_space(self) -> None:
        # ACT is the Zero Space progress counter as well as its gate, so an
        # empty item list must not make the client withhold it.
        addr = mmx5_client.SAVE_BASE + mmx5_client.OFF_INTRO
        client, ctx = MMX5Client(), self.ctx_for(0, 0)
        await run_watcher(self.save(flags=0x81, act=7), client=client, ctx=ctx)
        self.assertEqual([w for w in ctx.writes if w[0] == addr], [])


class TestAllMavericksEndgameGate(unittest.IsolatedAsyncioTestCase):
    """Two independent doors open the endgame early, and each needs its own
    fix. The disc edit moves the shuttle era from 6 kills to 8. This covers the
    other one: a SUCCESSFUL Enigma resolves the colony by itself and is offered
    from 2 kills, so early launcher parts could open Zero Space without the
    shuttle ever being reached."""

    @staticmethod
    def ctx_with_parts(goal: int, part_name: str, count: int = 4,
                       noise: int = 3) -> FakeContext:
        """Build a context from the world's REAL item ids and a REAL name
        lookup, not a stub that answers every code with one name.

        A constant lambda hides the failure that actually matters: the client
        counts parts by mapping received item CODES through lookup_in_game, so
        a wrong id or a lookup that answers differently than expected breaks
        the count while a stubbed test still passes. The inventory below also
        carries unrelated items, because "count only the right ones" is the
        real job."""
        from ..items import item_table
        code_of = {name: data.code for name, data in item_table.items()}
        id_to_name = {data.code: name for name, data in item_table.items()}

        received = [SimpleNamespace(item=code_of[part_name])] * count
        # Unrelated items that must NOT be counted as launcher parts.
        for filler in (names.CSHOT, names.DARK_HOLD, names.SMALL_ENERGY)[:noise]:
            received.append(SimpleNamespace(item=code_of[filler]))
        # The OTHER launcher part must not be counted as this one either.
        other = (names.SHUTTLE_PART if part_name == names.ENIGMA_PART
                 else names.ENIGMA_PART)
        received.append(SimpleNamespace(item=code_of[other]))

        ctx = FakeContext()
        ctx.slot_data = {"goal": goal, "boss_difficulty": 1}
        ctx.items_received = received
        ctx.item_names = SimpleNamespace(
            lookup_in_game=lambda code: id_to_name[code])
        return ctx

    @staticmethod
    def score_mod_writes(ctx: FakeContext) -> list:
        addr = mmx5_client.SAVE_BASE + mmx5_client.OFF_SCORE_MOD
        return [w[1][0] for w in ctx.writes if w[0] == addr]

    async def run_powered(self, ctx: FakeContext, weapons: int,
                          score_mod: int, flags: int = 0) -> int:
        """Effective launch-score modifier after one cycle: the last value the
        client pinned, or the starting value if it left the byte alone. The
        client only writes on a difference, so "no write" is a RESULT, not an
        absence of one - asserting on writes alone would misread it."""
        client = MMX5Client()
        client.ap_patched = True
        save = bytearray(make_save(max_hp=0x20, weapons=weapons))
        save[mmx5_client.OFF_SCORE_MOD] = score_mod
        save[mmx5_client.OFF_LAUNCH_FLAGS] = flags
        await run_watcher(bytes(save), client=client, ctx=ctx)
        writes = self.score_mod_writes(ctx)
        return writes[-1] if writes else score_mod

    async def test_enigma_is_not_powered_before_all_eight(self) -> None:
        ctx = self.ctx_with_parts(mmx5_client.GOAL_ALL_MAVERICKS, names.ENIGMA_PART)
        # 2 kills, full Enigma set, and the score already powered - the client
        # must pin it back down.
        powered = await self.run_powered(ctx, weapons=0x03, score_mod=1)
        self.assertEqual(powered, 0,
                         "a full Enigma set powered a launch at 2 kills, which "
                         "resolves the colony and opens the endgame early")

    async def test_the_full_set_still_powers_a_launch(self) -> None:
        # Positive control: at 8 kills a complete set must still work.
        ctx = self.ctx_with_parts(mmx5_client.GOAL_ALL_MAVERICKS, names.SHUTTLE_PART)
        powered = await self.run_powered(
            ctx, weapons=0xFF, score_mod=0,
            flags=mmx5_client.LAUNCH_ENIGMA_FIRED)
        self.assertEqual(powered, mmx5_client.LAUNCH_SCORE_READY,
                         "a full shuttle set did not power a launch at 8 kills")

    async def test_the_next_launcher_is_the_games_flag_not_the_kill_count(self) -> None:
        # The shuttle is offered as soon as the Enigma has been used, and the
        # Enigma is still first at 8 kills if it has not been. Each must be
        # judged on its OWN parts.
        for part, flags, weapons, ready in (
                (names.SHUTTLE_PART, 0x01, 0x03, True),
                (names.ENIGMA_PART, 0x01, 0x03, False),
                (names.ENIGMA_PART, 0x00, 0xFF, True),
                (names.SHUTTLE_PART, 0x00, 0xFF, False)):
            with self.subTest(part=part, flags=flags, weapons=weapons):
                ctx = self.ctx_with_parts(mmx5_client.GOAL_SIGMA, part)
                powered = await self.run_powered(ctx, weapons=weapons,
                                                 score_mod=0, flags=flags)
                self.assertEqual(
                    powered, mmx5_client.LAUNCH_SCORE_READY if ready else 0)

    async def test_the_sigma_goal_still_powers_the_enigma_early(self) -> None:
        # The permissive goal keeps vanilla's story flavour untouched.
        ctx = self.ctx_with_parts(mmx5_client.GOAL_SIGMA, names.ENIGMA_PART)
        powered = await self.run_powered(ctx, weapons=0x03, score_mod=0)
        self.assertEqual(powered, mmx5_client.LAUNCH_SCORE_READY,
                         "the sigma goal stopped powering the Enigma early")


class TestGoalDiscEdits(unittest.TestCase):
    """Only the launch goal changes the disc.

    all_mavericks used to raise the story-chapter shuttle threshold from 6
    kills to 8. That edit worked exactly as disassembled and STILL did not gate
    the endgame - the chapter ladder never controlled access, so a player at 6
    kills reached Zero Space on a disc carrying it. It only delayed the story
    announcement and Dynamo. The gate is now ACT, client-side, and this
    exists to stop the edit coming back."""

    @staticmethod
    def rows(**options) -> set:
        return {(e["addr"], e["hex"], e["region"])
                for e in seed_edits_for(**options)}

    def test_the_endgame_goals_emit_no_disc_edit_of_their_own(self) -> None:
        # Both NEED the launches: a failed shuttle opens the endgame.
        from .. import Rom
        from ..options import Goal
        certain = {(a, p.hex(), r) for a, p, r in Rom.SHUTTLE_CERTAIN}
        for goal in (Goal.option_sigma, Goal.option_all_mavericks):
            self.assertEqual(self.rows(goal=goal), certain,
                             f"goal {goal} emitted a disc edit; the endgame "
                             f"gate belongs in the client (ACT), not the disc")

    def test_the_launch_goal_locks_every_launch_under_either_odds(self) -> None:
        from .. import Rom
        from ..options import Goal, LaunchOdds
        lock = {(a, p.hex(), r) for a, p, r in Rom.LAUNCH_LOCK}
        self.assertEqual(len(lock), 4)
        for goal in (Goal.option_launch, Goal.option_mavericks_launch_sigma):
            for odds in (LaunchOdds.option_deterministic,
                         LaunchOdds.option_vanilla):
                with self.subTest(goal=goal, odds=odds):
                    self.assertEqual(self.rows(goal=goal, launch_odds=odds)
                                     - self.rows(launch_odds=odds), lock)

    def test_every_launch_edit_maps_to_its_own_sector(self) -> None:
        # Three cutscene modules share one RAM base, so a wrong region name
        # would patch a different cutscene and still look right by address.
        from .. import Rom, disc
        sectors = {region: disc.addr_to_disc(0x800FA000, region) // 2352
                   for region in ("launch overlay", "enigma fallout overlay",
                                  "shuttle overlay")}
        self.assertEqual(sectors, {"launch overlay": 24319,
                                   "enigma fallout overlay": 24322,
                                   "shuttle overlay": 24325})
        for addr, payload, region in Rom.SHUTTLE_CERTAIN + Rom.LAUNCH_LOCK:
            for at in range(addr, addr + len(payload)):
                disc.addr_to_disc(at, region)

    def test_the_hub_region_still_resolves_separately(self) -> None:
        # Kept even though nothing patches there now: the hub and results
        # overlays share a RAM base and differ only by sector, and that mapping
        # is load-bearing research. If they ever collapse to one offset, a
        # future edit would silently land in unrelated code.
        from .. import disc
        hub = disc.addr_to_disc(0x800EEFBC, "hub overlay")
        results = disc.addr_to_disc(0x800EEFBC, "results overlay")
        self.assertNotEqual(hub, results)


class TestTextSkipSeedEdits(unittest.TestCase):
    """Text skip is two NOPs in the message state machine. Both must be emitted
    together - instant text without auto-advance just moves the waiting - and
    neither may appear when the option is off."""

    @staticmethod
    def edits_for(text_skip: int, goal_value: int | None = None) -> list:
        from ..options import Goal
        return seed_edits_for(
            text_skip=text_skip,
            goal=goal_value if goal_value is not None else Goal.option_sigma)

    def test_off_emits_no_text_edits(self) -> None:
        from .. import Rom
        addrs = {e["addr"] for e in self.edits_for(0)}
        self.assertNotIn(Rom.TEXT_INSTANT_ADDR, addrs)
        self.assertNotIn(Rom.TEXT_ADVANCE_ADDR, addrs)

    def test_on_emits_both_nops(self) -> None:
        from .. import Rom
        edits = {e["addr"]: e for e in self.edits_for(1)}
        for addr in (Rom.TEXT_INSTANT_ADDR, Rom.TEXT_ADVANCE_ADDR):
            self.assertIn(addr, edits, f"0x{addr:08X} missing")
            self.assertEqual(bytes.fromhex(edits[addr]["hex"]), Rom.TEXT_NOP)
            self.assertEqual(edits[addr]["region"], "SLUS exe")

    def test_the_goal_adds_nothing_to_the_disc(self) -> None:
        # all_mavericks is entirely client-side now, so a seed with it plus
        # text skip carries exactly the two text NOPs and nothing else beyond
        # the shuttle edits every deterministic seed has.
        from ..options import Goal
        from .. import Rom
        addrs = {e["addr"] for e in self.edits_for(1, Goal.option_all_mavericks)}
        addrs -= {addr for addr, _payload, _region in Rom.SHUTTLE_CERTAIN}
        self.assertEqual(addrs, {Rom.TEXT_INSTANT_ADDR, Rom.TEXT_ADVANCE_ADDR})

    def test_the_patched_sites_hold_the_expected_vanilla_branches(self) -> None:
        # Guards against the addresses drifting: these are the two `beqz $v1`
        # branches the whole feature depends on. Ground truth is also checked
        # against the real disc by mmx5_build_patch.py's selftest.
        from .. import Rom
        self.assertEqual(Rom.TEXT_INSTANT_VANILLA, bytes.fromhex("02006010"))
        self.assertEqual(Rom.TEXT_ADVANCE_VANILLA, bytes.fromhex("ec006010"))


class TestLaunchOdds(unittest.IsolatedAsyncioTestCase):
    """`vanilla` restores the game's own roll and hands it a SCORE in the band
    matching the parts held, instead of the flat 0/1 that deterministic odds
    use. Bands (resolution ladder at 0x800FA0D8): 0x01-0x14 6.25%,
    0x15-0x28 12.5%, 0x29-0x3C 37.5%, 0x3D-0x50 75%, <=0 never."""

    @staticmethod
    async def score_for(goal: int, odds: int, weapons: int,
                        enigma: int = 0, shuttle: int = 0,
                        flags: int = 0) -> int:
        ctx = FakeContext()
        ctx.slot_data = {"goal": goal, "boss_difficulty": 1, "launch_odds": odds}
        from ..items import item_table
        code_of = {n: d.code for n, d in item_table.items()}
        id_to_name = {d.code: n for n, d in item_table.items()}
        ctx.items_received = (
            [SimpleNamespace(item=code_of[names.ENIGMA_PART])] * enigma +
            [SimpleNamespace(item=code_of[names.SHUTTLE_PART])] * shuttle)
        ctx.item_names = SimpleNamespace(lookup_in_game=lambda c: id_to_name[c])
        client = MMX5Client()
        client.ap_patched = True
        save = bytearray(make_save(max_hp=0x20, weapons=weapons))
        save[mmx5_client.OFF_SCORE_MOD] = 0xFF   # forces a pin every time
        save[mmx5_client.OFF_LAUNCH_FLAGS] = flags
        await run_watcher(bytes(save), client=client, ctx=ctx)
        addr = mmx5_client.SAVE_BASE + mmx5_client.OFF_SCORE_MOD
        writes = [w[1][0] for w in ctx.writes if w[0] == addr]
        return writes[-1] if writes else 0xFF

    async def test_deterministic_is_still_a_flat_flag(self) -> None:
        for held, expected in ((4, mmx5_client.LAUNCH_SCORE_READY), (3, 0), (0, 0)):
            score = await self.score_for(mmx5_client.GOAL_SIGMA, 0, 0x03, enigma=held)
            self.assertEqual(score, expected)

    async def test_the_launch_goal_gives_no_score_before_all_eight(self) -> None:
        # On a current disc this 0 is also what keeps the prompt locked, so it
        # has to hold for both odds and both launchers.
        for goal in sorted(mmx5_client.LAUNCH_LOCK_GOALS):
            for odds in (0, mmx5_client.LAUNCH_ODDS_VANILLA):
                for flags in (0x00, 0x01):
                    for enigma, shuttle in ((0, 0), (4, 0), (0, 4), (4, 3), (3, 4)):
                        with self.subTest(goal=goal, odds=odds, flags=flags,
                                          enigma=enigma, shuttle=shuttle):
                            self.assertEqual(await self.score_for(
                                goal, odds, 0xFF, enigma, shuttle, flags), 0)
                    self.assertGreater(await self.score_for(
                        goal, odds, 0xFF, 4, 4, flags), 0)

    async def test_only_the_combined_goal_also_waits_for_the_kills(self) -> None:
        for odds in (0, mmx5_client.LAUNCH_ODDS_VANILLA):
            for flags in (0x00, 0x01):
                self.assertEqual(await self.score_for(
                    mmx5_client.GOAL_MAVERICKS_LAUNCH_SIGMA, odds, 0x7F, 4, 4,
                    flags), 0)
                self.assertGreater(await self.score_for(
                    mmx5_client.GOAL_LAUNCH, odds, 0x00, 4, 4, flags), 0)

    async def test_the_shuttles_own_accumulators_are_pinned(self) -> None:
        # The bug behind the 2026-12 report: the shuttle sums 0x1CC6..C9, the
        # client held only the Enigma's 0x1CC2..C5, and seven kills were worth
        # a 75% launch with no parts.
        ctx = FakeContext()
        ctx.slot_data = {"goal": mmx5_client.GOAL_SIGMA, "boss_difficulty": 1}
        client = MMX5Client()
        client.ap_patched = True
        save = bytearray(make_save(max_hp=0x20))
        shuttle = 0x0D1CC6 - mmx5_client.SAVE_BASE
        save[shuttle:shuttle + 4] = bytes((2, 3, 2, 4))
        await run_watcher(bytes(save), client=client, ctx=ctx)
        ram = bytearray(save)
        for addr, data, _domain in ctx.writes:
            at = addr - mmx5_client.SAVE_BASE
            if 0 <= at < len(ram):
                ram[at:at + len(data)] = bytes(data)
        self.assertEqual(bytes(ram[shuttle:shuttle + 4]), bytes(4))

    async def test_enigma_bands(self) -> None:
        # No parts -> 6.25%; any parts -> 12.5% (extra Enigma parts add
        # nothing in the original game either).
        V = mmx5_client.LAUNCH_ODDS_VANILLA
        none = await self.score_for(mmx5_client.GOAL_SIGMA, V, 0x03)
        some = await self.score_for(mmx5_client.GOAL_SIGMA, V, 0x03, enigma=1)
        self.assertEqual(none, mmx5_client.LAUNCH_SCORE_6)
        self.assertEqual(some, mmx5_client.LAUNCH_SCORE_12)

    async def test_shuttle_bands(self) -> None:
        V = mmx5_client.LAUNCH_ODDS_VANILLA
        USED = mmx5_client.LAUNCH_ENIGMA_FIRED   # the shuttle is next
        for held, expected in ((0, mmx5_client.LAUNCH_SCORE_12),
                               (2, mmx5_client.LAUNCH_SCORE_37),
                               (3, mmx5_client.LAUNCH_SCORE_75)):
            self.assertEqual(await self.score_for(
                mmx5_client.GOAL_SIGMA, V, 0x3F, shuttle=held, flags=USED),
                expected)

    async def test_all_mavericks_gate_beats_vanilla_odds(self) -> None:
        # A successful launch before 8 kills would open the endgame ahead of
        # the goal, so the gate has to win over any odds setting.
        score = await self.score_for(mmx5_client.GOAL_ALL_MAVERICKS,
                                     mmx5_client.LAUNCH_ODDS_VANILLA,
                                     0x3F, shuttle=4)
        self.assertEqual(score, 0,
                         "a launch could succeed before all 8 Mavericks were down")

    def test_vanilla_restores_the_disc_roll(self) -> None:
        from ..options import LaunchOdds
        from .. import Rom
        edits = {e["addr"]: e for e in
                 seed_edits_for(launch_odds=LaunchOdds.option_vanilla)}
        self.assertIn(Rom.LAUNCH_ROLL_ADDR, edits)
        self.assertEqual(bytes.fromhex(edits[Rom.LAUNCH_ROLL_ADDR]["hex"]),
                         Rom.LAUNCH_ROLL_VANILLA)
        self.assertEqual(edits[Rom.LAUNCH_ROLL_ADDR]["region"], "launch overlay")

        self.assertFalse({a for a, _p, _r in Rom.SHUTTLE_CERTAIN} & set(edits),
                         "vanilla odds took the shuttle's own roll away")

    def test_deterministic_neutralises_all_three_rolls(self) -> None:
        # The Enigma's comes from BASE_EDITS, so a seed edit must not undo it.
        from .. import Rom, disc
        base = {(a, r): p for a, p, r in disc.BASE_EDITS}
        self.assertEqual(base[Rom.LAUNCH_ROLL_ADDR, Rom.LAUNCH_ROLL_REGION],
                         Rom.LAUNCH_ROLL_ZERO)
        edits = {(e["addr"], e["region"]): bytes.fromhex(e["hex"])
                 for e in seed_edits_for()}
        self.assertNotIn((Rom.LAUNCH_ROLL_ADDR, Rom.LAUNCH_ROLL_REGION), edits)
        self.assertEqual(edits[0x800EE9EC, "hub overlay"], Rom.LAUNCH_ROLL_ZERO)
        self.assertEqual(edits[0x800FA07C, "shuttle overlay"], Rom.LAUNCH_ROLL_ZERO)


class TestEndgameWithholding(unittest.IsolatedAsyncioTestCase):
    """ACT (0x800D1C79) is what actually opens Zero Space - live-verified by
    poking it from 5 to 2 and watching Zero Space vanish. The story-chapter
    ladder does NOT gate access; the disc edit that moved the shuttle era to 8
    kills only delayed the announcement, and a player at 6 kills still reached
    Zero Space. This is the real gate, and it matters because Sigma does not
    respawn: reach him short of 8 and the goal can never fire."""

    @staticmethod
    def ctx_for(goal: int) -> FakeContext:
        ctx = FakeContext()
        ctx.slot_data = {"goal": goal, "boss_difficulty": 1}
        return ctx

    @staticmethod
    def act_writes(ctx: FakeContext) -> list:
        addr = mmx5_client.SAVE_BASE + mmx5_client.OFF_INTRO
        return [w[1][0] for w in ctx.writes if w[0] == addr]

    async def test_endgame_is_withheld_below_eight_kills(self) -> None:
        client = MMX5Client()
        ctx = self.ctx_for(mmx5_client.GOAL_ALL_MAVERICKS)
        # Establish a legitimate pre-endgame ACT, then resolve the colony early.
        await run_watcher(make_save(max_hp=0x20, intro=2, weapons=0x3F),
                          client=client, ctx=ctx)
        await run_watcher(make_save(max_hp=0x20, intro=mmx5_client.ENDGAME_ACT,
                                    weapons=0x3F), client=client, ctx=ctx)
        self.assertIn(2, self.act_writes(ctx),
                      "Zero Space was left open at 6 kills - a player can reach "
                      "Sigma, kill him, and strand the run")

    async def test_it_is_given_back_at_eight(self) -> None:
        client = MMX5Client()
        ctx = self.ctx_for(mmx5_client.GOAL_ALL_MAVERICKS)
        await run_watcher(make_save(max_hp=0x20, intro=2, weapons=0x3F),
                          client=client, ctx=ctx)
        await run_watcher(make_save(max_hp=0x20, intro=mmx5_client.ENDGAME_ACT,
                                    weapons=0x3F), client=client, ctx=ctx)
        await run_watcher(make_save(max_hp=0x20, intro=2, weapons=0xFF),
                          client=client, ctx=ctx)
        self.assertIn(mmx5_client.ENDGAME_ACT, self.act_writes(ctx),
                      "the endgame was never handed back - Sigma unreachable")

    async def test_other_goals_are_untouched(self) -> None:
        for goal in (mmx5_client.GOAL_SIGMA, mmx5_client.GOAL_LAUNCH):
            client = MMX5Client()
            ctx = self.ctx_for(goal)
            await run_watcher(make_save(max_hp=0x20, intro=mmx5_client.ENDGAME_ACT,
                                        weapons=0x3F), client=client, ctx=ctx)
            self.assertEqual(self.act_writes(ctx), [],
                             f"goal {goal} had its story ACT rewritten")

    async def test_training_act_is_never_stored_as_a_restore_value(self) -> None:
        # Training stamps 0x0A into the same byte. It must not be remembered as
        # a legitimate pre-endgame value and written back into a real save.
        client = MMX5Client()
        ctx = self.ctx_for(mmx5_client.GOAL_ALL_MAVERICKS)
        await run_watcher(make_save(max_hp=0x20, intro=mmx5_client.TRAINING_ACT),
                          client=client, ctx=ctx)
        self.assertNotEqual(client.last_pre_endgame_act,
                            mmx5_client.TRAINING_ACT)


class TestStubAbsentFallback(unittest.IsolatedAsyncioTestCase):
    """`run_watcher` used to hard-code the stub probe to STUBBED, which made
    the stub-absent fallback structurally untestable - the same harness
    default that hid the hybrid-mode bug for four releases (see
    test_unpatched_disc.py)."""

    async def test_hearts_come_from_save_bits_without_the_stub(self) -> None:
        client = MMX5Client()
        ctx = await run_watcher(make_save(max_hp=0x20, intro=2, hearts=0x01),
                                client=client,
                                stub_probe=mmx5_client.STUB_PROBE_VANILLA)
        self.assertFalse(client.stub_present)
        stage = mmx5_client.HEART_BIT_TO_STAGE[0]
        self.assertIn(location_table[names.heart_location(stage)],
                      ctx.checked_location_ids(),
                      "without the stub, heart checks must come from save bits")


class TestGoalOptionWiring(unittest.TestCase):
    """The option values and the client's goal constants are declared in two
    places and must agree - slot_data carries the raw int between them."""

    def test_default_goal_is_all_mavericks(self) -> None:
        from ..options import Goal
        self.assertEqual(Goal.default, Goal.option_all_mavericks)

    def test_client_constants_match_the_option_values(self) -> None:
        from ..options import Goal
        self.assertEqual(mmx5_client.GOAL_SIGMA, Goal.option_sigma)
        self.assertEqual(mmx5_client.GOAL_LAUNCH, Goal.option_launch)
        self.assertEqual(mmx5_client.GOAL_ALL_MAVERICKS, Goal.option_all_mavericks)
        self.assertEqual(mmx5_client.GOAL_MAVERICKS_LAUNCH_SIGMA,
                         Goal.option_mavericks_launch_sigma)

    def test_both_sides_agree_on_which_goals_lock_the_launches(self) -> None:
        # The disc locks by the option, the client unlocks by its own set. A
        # goal in only one of them could never launch, or never be locked.
        from ..options import Goal
        locked = {value for value in Goal.options.values()
                  if Goal(value).locks_launches}
        self.assertEqual(locked, set(mmx5_client.LAUNCH_LOCK_GOALS))
        # Every goal must end somewhere.
        self.assertEqual(set(Goal.options.values()),
                         set(mmx5_client.ENDING_GOALS) | {mmx5_client.GOAL_LAUNCH})


if __name__ == "__main__":
    unittest.main()
