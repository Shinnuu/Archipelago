"""The client against a simulated game: a block of memory that the fake BizHawk
reads from and writes to, and a fake server context."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from NetUtils import ClientStatus

from .. import client as c
from .. import disc, names
from ..items import item_table
from ..locations import location_table, locations_for
from ..pickups import INTRO_PICKUPS, PICKUP_BY_ADDRESS, PICKUPS

SEED = "TESTSEED"
# Clearing the intro sends all of these, because it is only ever played once.
INTRO = {names.INTRO_CLEAR, *(p.location for p in INTRO_PICKUPS)}
WALRUS_EX = names.tank_location(names.WALRUS, names.EX_TANK)


class FakeContext:
    def __init__(self, character: int = names.X, slot: int = 1, **options) -> None:
        self.server = object()
        self.slot, self.team = slot, 0
        self.server_seed_name = SEED
        self.bizhawk_ctx = None
        self.slot_data = {"character": character, "stage_unlocks": 0, "pickupsanity": 1,
                          "death_link": 0, **options}
        self.items_received = []
        self.checked_locations: set[int] = set()
        self.missing_locations = {location_table[n] for n in locations_for(character, True, True)}
        self.stored_data: dict = {}
        self.tags: set[str] = set()
        self.player_names = {slot: "Me"}
        self.finished_game = False
        self.sent: list[dict] = []
        self.deaths: list[str] = []

    @property
    def server_locations(self) -> set[int]:
        return self.missing_locations | self.checked_locations

    def set_notify(self, *keys: str) -> None:
        for key in keys:
            self.stored_data.setdefault(key, None)      # the server answers at once

    async def send_msgs(self, msgs: list[dict]) -> None:
        self.sent += msgs
        for msg in msgs:
            if msg["cmd"] == "Set":
                self.stored_data[msg["key"]] = msg["operations"][0]["value"]

    async def check_locations(self, codes) -> set[int]:
        new = set(codes) & self.missing_locations
        self.missing_locations -= new
        self.checked_locations |= new
        return new

    async def update_death_link(self, on: bool) -> None:
        self.tags.add("DeathLink")

    async def send_death(self, text: str = "") -> None:
        self.deaths.append(text)

    # -- test helpers --
    def give(self, *items: str) -> None:
        self.items_received += [SimpleNamespace(item=item_table[i].code) for i in items]

    @property
    def checked(self) -> set[str]:
        return {c.LOCATION_NAME[code] for code in self.checked_locations}


class ClientTest(unittest.IsolatedAsyncioTestCase):
    character = names.X
    options: dict = {}

    def setUp(self) -> None:
        self.mem = bytearray(0x200000)
        self.ctx = FakeContext(self.character, **self.options)
        self.client = c.MMX4Client()
        self.fail_guards = False
        seed = disc.SeedData(disc.seed_identity(SEED, 1).hex(), [], True, 0xFF)
        self.put(c.BLOCK, disc.ap_block(seed))
        self.put(c.TITLE_MODE, [6])
        self.engine(c.E_CHARACTER, self.character)
        self.engine(c.E_LIVES, 2)
        self.engine(c.E_MAX_HP, 0x20)
        self.engine(c.E_STORY, 3)
        self.engine(c.E_STATE, c.STATE_STAGE)
        self.engine(c.E_STAGE, 1)
        self.player(c.P_STATE, c.PLAYER_NORMAL)
        self.player(c.P_HP, 0x20)
        for i in range(9):
            self.player(c.P_ENERGY + i, 0x30)

        async def read(_ctx, reads):
            return [bytes(self.mem[at:at + size]) for at, size, _domain in reads]

        async def guarded_write(_ctx, writes, guards):
            if self.fail_guards or any(bytes(self.mem[at:at + len(v)]) != bytes(v)
                                       for at, v, _domain in guards):
                return False
            for at, value, _domain in writes:
                self.put(at, value)
            return True

        self.shown: list[str] = []

        async def display_message(_ctx, message):
            self.shown.append(message)

        for name, fake in (("read", read), ("guarded_write", guarded_write), ("display_message", display_message)):
            patcher = patch.object(c.bizhawk, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def put(self, at: int, data) -> None:
        self.mem[at:at + len(data)] = bytes(data)

    def engine(self, offset: int, value: int) -> None:
        self.mem[c.ENGINE + offset] = value

    def player(self, offset: int, value: int) -> None:
        self.mem[c.PLAYER + offset] = value

    def e(self, offset: int) -> int:
        return self.mem[c.ENGINE + offset]

    def p(self, offset: int) -> int:
        return self.mem[c.PLAYER + offset]

    def b(self, offset: int) -> int:
        return self.mem[c.BLOCK + offset]

    async def poll(self, times: int = 2) -> None:
        for _ in range(times):
            await self.client.game_watcher(self.ctx)

    async def settle(self) -> None:
        """Past the first contact, with the intro already sent."""
        self.ctx.checked_locations |= {location_table[n] for n in INTRO}
        await self.poll()


class TestIdentification(ClientTest):
    async def test_only_our_discs(self) -> None:
        self.assertTrue(await self.client.validate_rom(self.ctx))
        self.put(c.BLOCK, bytes(8))
        self.assertFalse(await self.client.validate_rom(self.ctx))

    async def test_a_disc_from_another_seed_is_left_alone(self) -> None:
        self.ctx.server_seed_name = "OTHER"
        self.engine(c.E_KILLS, 0xFF)
        self.ctx.give(names.LIGHTNING_WEB)
        before = bytes(self.mem)
        with self.assertLogs("Client", "ERROR"):
            await self.poll(4)
        self.assertEqual(bytes(self.mem), before)
        self.assertFalse(self.ctx.checked_locations)

    async def test_the_same_seed_but_another_slot_is_refused(self) -> None:
        self.ctx.slot = 2
        self.ctx.checked_locations |= {location_table[n] for n in INTRO}
        self.engine(c.E_KILLS, 1)
        await self.poll(4)
        self.assertEqual(self.ctx.checked, INTRO)

    async def test_wrong_character(self) -> None:
        await self.settle()
        self.engine(c.E_CHARACTER, names.ZERO)
        self.engine(c.E_KILLS, 0xFF)
        self.ctx.give(names.SOUL_BODY)
        with self.assertLogs("Client", "ERROR"):
            await self.poll(4)
        self.assertEqual(self.ctx.checked, INTRO)
        self.assertEqual(self.e(c.E_AP_WEAPONS), 0)


class TestChecks(ClientTest):
    async def test_a_new_game_sends_nothing(self) -> None:
        self.engine(c.E_STORY, 0)
        await self.poll(3)
        self.assertFalse(self.ctx.checked_locations)
        self.engine(c.E_STORY, 2)
        await self.poll()
        self.assertEqual(self.ctx.checked, INTRO)

    async def test_an_intro_pickup_sends_only_itself(self) -> None:
        self.engine(c.E_STORY, 1)
        self.engine(c.E_STAGE, 0)
        await self.poll()
        first, *others = INTRO_PICKUPS
        self.put(c.BLOCK + disc.OFF_PICKUP_RECORD + first.index, [1])
        await self.poll()
        self.assertEqual(self.ctx.checked, {first.location})
        self.assertEqual(len(others), 2)
        self.engine(c.E_STORY, 2)                       # cleared, with two of them missed
        await self.poll()
        self.assertEqual(self.ctx.checked, INTRO)

    async def test_a_seed_without_the_intro_pickups(self) -> None:
        """Made by 0.1.0, or with Pickupsanity off: the server must never hear of them."""
        extra = {location_table[p.location] for p in INTRO_PICKUPS}
        self.ctx.missing_locations -= extra
        self.engine(c.E_STORY, 0)
        await self.poll()
        self.engine(c.E_STORY, 3)
        await self.poll()
        self.assertEqual(self.ctx.checked, {names.INTRO_CLEAR})

    async def test_they_do_not_let_held_checks_go(self) -> None:
        """A save from another seed, on a slot made before they existed: locations the seed
        does not have are no sign that the save belongs to it."""
        self.ctx.missing_locations -= {location_table[p.location] for p in INTRO_PICKUPS}
        self.engine(c.E_KILLS, 3)
        held = [names.INTRO_CLEAR, names.boss_location(names.STAGES[0]), names.boss_location(names.STAGES[1])]
        self.ctx.stored_data["mmx4_held_0_1"] = [location_table[n] for n in held]
        await self.poll(4)
        self.assertFalse(self.ctx.checked_locations)

    async def test_kills_and_hearts(self) -> None:
        await self.settle()
        self.engine(c.E_KILLS, names.STAGE_BIT[names.OWL])
        self.engine(c.E_HEARTS, names.STAGE_BIT[names.BEAST])
        await self.poll()
        self.assertEqual(self.ctx.checked, {*INTRO, names.boss_location(names.OWL),
                                            names.heart_location(names.BEAST)})

    async def test_one_poll_is_never_enough(self) -> None:
        await self.settle()
        self.engine(c.E_KILLS, 1)
        await self.poll(1)
        self.assertEqual(self.ctx.checked, INTRO)
        await self.poll(1)
        self.assertIn(names.boss_location(names.SPIDER), self.ctx.checked)

    async def test_tanks_come_from_the_record_not_from_owning_one(self) -> None:
        await self.settle()
        self.engine(c.E_TANKS, 0xF0)
        await self.poll()
        self.assertEqual(self.ctx.checked, INTRO)
        for (stage, tank, bit) in names.TANKS:
            self.engine(c.E_TANK_RECORD, bit >> 8)
            await self.poll()
            self.assertIn(names.tank_location(stage, tank), self.ctx.checked)

    async def test_capsules_and_pickups(self) -> None:
        await self.settle()
        pickup = PICKUP_BY_ADDRESS[0x800F5868]
        self.put(c.BLOCK + disc.OFF_CAPSULE + 3, [1])
        self.put(c.BLOCK + disc.OFF_PICKUP_RECORD + pickup.index, [1])
        await self.poll()
        self.assertEqual(self.ctx.checked, {*INTRO, names.CAPSULE_PLASMA, pickup.location})

    async def test_story_steps(self) -> None:
        await self.settle()
        for story, expected in ((4, names.COLONEL_1), (7, names.COLONEL_2), (0x0A, names.GENERAL)):
            self.engine(c.E_STORY, story)
            await self.poll()
            self.assertIn(expected, self.ctx.checked)
        self.assertIn(names.DOUBLE, self.ctx.checked)

    async def test_double_is_sent_before_general(self) -> None:
        await self.settle()
        self.engine(c.E_STORY, 9)
        self.engine(c.E_STAGE, 0xB)
        await self.poll()
        self.assertNotIn(names.DOUBLE, self.ctx.checked)
        self.engine(c.E_SECTION, 1)
        await self.poll()
        self.assertIn(names.DOUBLE, self.ctx.checked)
        self.assertNotIn(names.GENERAL, self.ctx.checked)

    async def test_rematches(self) -> None:
        await self.settle()
        self.engine(c.E_REMATCH, 1)                     # the boss intro flag in a normal stage
        await self.poll()
        self.assertEqual(self.ctx.checked, INTRO)
        self.engine(c.E_STAGE, 0xC)
        self.engine(c.E_REMATCH, 0)
        self.engine(c.E_REMATCH + 5, 1)
        await self.poll()
        self.assertEqual(self.ctx.checked, {*INTRO, names.rematch_location(names.SPIDER)})
        self.engine(c.E_REMATCH + 5, 0)
        self.engine(c.E_SECTION, 1)
        await self.poll()
        self.assertLessEqual({names.rematch_location(s) for s in names.STAGES}, self.ctx.checked)

    async def test_title_demos_are_ignored(self) -> None:
        await self.settle()
        self.put(c.TITLE_MODE, [c.TITLE_MODE_DEMO])
        self.engine(c.E_KILLS, 0xFF)
        self.engine(c.E_STORY, 0x0A)
        self.ctx.give(names.LIGHTNING_WEB)
        await self.poll(5)
        self.assertEqual(self.ctx.checked, INTRO)
        self.assertEqual(self.e(c.E_AP_WEAPONS), 0)

    async def test_other_screens_are_not_believed(self) -> None:
        await self.settle()
        self.engine(c.E_KILLS, 0xFF)
        for state in (0, 1, 2, 4, 5, 8, 0x0A, 0x0C):
            self.engine(c.E_STATE, state)
            await self.poll(3)
        self.assertEqual(self.ctx.checked, INTRO)


class TestZeroChecks(ClientTest):
    character = names.ZERO

    async def test_story_steps(self) -> None:
        await self.settle()
        self.engine(c.E_STORY, 4)                       # his video, not a fight
        await self.poll()
        self.assertEqual(self.ctx.checked, INTRO)
        game = c.Game(bytes(self.mem[c.ENGINE:c.ENGINE + c.ENGINE_LEN]), bytes(c.PLAYER_LEN),
                      bytes(c.BLOCK_LEN), 6)
        self.assertEqual(c.collected(game), INTRO)
        self.engine(c.E_STORY, 0x0A)
        await self.poll()
        self.assertEqual(self.ctx.checked, {*INTRO, names.COLONEL_2, names.IRIS, names.GENERAL})


class TestGrants(ClientTest):
    async def test_everything_for_x(self) -> None:
        await self.settle()
        self.ctx.give(names.RISING_FIRE, names.TWIN_SLASHER, names.ARMOR_LEGS, names.ARMOR_PLASMA,
                      names.SUB_TANK, names.EX_TANK, names.HEART_TANK, names.HEART_TANK)
        await self.poll()
        self.assertEqual(self.e(c.E_AP_WEAPONS), 0x88)
        self.assertEqual(self.p(c.P_WEAPONS), 0x88)
        self.assertEqual(self.e(c.E_ARMOR), 0x0C)
        self.assertEqual(self.e(c.E_ARM_TYPE), 2)
        self.assertEqual(self.b(disc.OFF_ARMS), 2)
        self.assertEqual(self.e(c.E_TANKS), 0x90)
        self.assertEqual(self.e(c.E_MAX_HP), 0x24)
        self.assertEqual(self.e(c.E_KILLS), 0)
        self.assertEqual(self.ctx.checked, INTRO)     # nothing reads back as a check

    async def test_the_charge_shot_is_named_once_both_are_owned(self) -> None:
        await self.settle()
        self.ctx.give(names.ARMOR_STOCK)
        await self.poll(4)
        self.assertEqual(self.shown, [])
        self.ctx.give(names.ARMOR_PLASMA)
        with self.assertLogs("Client", "INFO") as log:
            await self.poll(4)
        self.assertEqual(self.shown, ["Charge shot: Stock Charge (Select on the stage select changes it)"])
        self.assertIn(self.shown[0], log.output[-1])
        self.engine(c.E_ARM_TYPE, 2)                    # what Select does
        await self.poll(4)
        self.assertEqual(self.shown[1:], ["Charge shot: Plasma Shot"])

    async def test_second_sub_tank_and_full_life(self) -> None:
        await self.settle()
        self.ctx.give(*[names.SUB_TANK] * 2, names.W_TANK, *[names.HEART_TANK] * 9)
        await self.poll()
        self.assertEqual(self.e(c.E_TANKS), 0x70)
        self.assertEqual(self.e(c.E_MAX_HP), 0x30)

    async def test_starting_life_and_heart_value(self) -> None:
        await self.settle()
        self.ctx.slot_data.update(starting_hp=10, heart_tank_value=5)
        self.engine(c.E_MAX_HP, 10)
        self.ctx.give(names.HEART_TANK, names.HEART_TANK)
        await self.poll()
        self.assertEqual(self.e(c.E_MAX_HP), 20)
        self.ctx.slot_data.update(starting_hp=126, heart_tank_value=64)
        await self.poll()
        self.assertEqual(self.e(c.E_MAX_HP), 126)
        self.ctx.slot_data.update(starting_hp=None, heart_tank_value="x")
        self.engine(c.E_MAX_HP, 32)
        await self.poll()
        self.assertEqual(self.e(c.E_MAX_HP), 36)

    async def test_ultimate_armor_is_the_whole_set(self) -> None:
        await self.settle()
        self.ctx.give(names.ULTIMATE_ARMOR)
        await self.poll()
        self.assertEqual((self.e(c.E_SECRET_FORM), self.e(c.E_ARMOR), self.e(c.E_ARM_TYPE)), (1, 0x0F, 2))

    async def test_a_chosen_arm_part_is_left_alone(self) -> None:
        await self.settle()
        self.ctx.give(names.ARMOR_PLASMA)
        await self.poll()
        self.ctx.give(names.ARMOR_STOCK)
        await self.poll()
        self.assertEqual(self.e(c.E_ARM_TYPE), 2)
        self.engine(c.E_ARM_TYPE, 1)
        await self.poll()
        self.assertEqual(self.e(c.E_ARM_TYPE), 1)
        self.assertEqual(self.b(disc.OFF_ARMS), 3)

    async def test_no_weapons_before_the_intro_is_over(self) -> None:
        self.engine(c.E_STORY, 1)
        self.engine(c.E_STAGE, 0)
        self.ctx.give(names.SOUL_BODY, names.SUB_TANK)
        await self.poll(4)
        self.assertEqual((self.e(c.E_AP_WEAPONS), self.p(c.P_WEAPONS)), (0, 0))
        self.assertEqual(self.e(c.E_TANKS), 0x10)
        self.engine(c.E_STORY, 3)
        await self.poll()
        self.assertEqual(self.e(c.E_AP_WEAPONS), 4)

    async def test_the_live_weapon_byte_is_only_touched_in_play(self) -> None:
        await self.settle()
        self.ctx.give(names.LIGHTNING_WEB)
        self.engine(c.E_STATE, c.STATE_WEAPON_GET)
        await self.poll(3)
        self.assertEqual((self.e(c.E_AP_WEAPONS), self.p(c.P_WEAPONS)), (1, 0))
        self.engine(c.E_STATE, c.STATE_STAGE)
        self.player(c.P_STATE, c.PLAYER_DEAD)
        await self.poll(3)
        self.assertEqual(self.p(c.P_WEAPONS), 0)

    async def test_nothing_is_ever_removed(self) -> None:
        await self.settle()
        self.engine(c.E_ARMOR, 0x0F)
        self.engine(c.E_TANKS, 0xF0)
        self.engine(c.E_MAX_HP, 0x30)
        self.engine(c.E_AP_WEAPONS, 0xFF)
        self.engine(c.E_SECRET_FORM, 1)
        before = bytes(self.mem)
        await self.poll(3)
        self.assertEqual(bytes(self.mem), before)

    async def test_records_come_back_after_a_restart(self) -> None:
        pickup = PICKUPS[10]
        self.ctx.checked_locations |= {location_table[n] for n in (
            names.CAPSULE_LEGS, WALRUS_EX, pickup.location)}
        await self.poll()
        self.assertEqual(self.b(disc.OFF_CAPSULE + 4), 1)
        self.assertEqual(self.e(c.E_TANK_RECORD), 0x80)
        self.assertEqual(self.b(disc.OFF_PICKUP_MODE + pickup.index), 1)
        self.assertEqual(self.b(disc.OFF_PICKUP_MODE + 11), 0)
        self.assertEqual(self.e(c.E_TANKS), 0)          # collecting it is not owning it


class TestStageUnlocks(ClientTest):
    options = {"stage_unlocks": 1}

    async def test_codes_open_stages(self) -> None:
        self.put(c.BLOCK + disc.OFF_ACCESS, [0x01])
        self.put(c.BLOCK + disc.OFF_GREY, [0xFE])
        self.engine(c.E_STATE, c.STATE_STAGE_SELECT)
        await self.settle()
        self.ctx.give(names.access_item(names.OWL))
        await self.poll()
        self.assertEqual((self.b(disc.OFF_ACCESS), self.b(disc.OFF_GREY)), (0x41, 0xBE))


class TestFiller(ClientTest):
    async def test_applied_once(self) -> None:
        await self.settle()
        self.player(c.P_HP, 5)
        self.ctx.give(names.SMALL_LIFE_ENERGY, names.EXTRA_LIFE)
        await self.poll(5)
        self.assertEqual(self.p(c.P_HP), 9)
        self.assertEqual(self.e(c.E_LIVES), 3)

    async def test_not_repeated_on_connect(self) -> None:
        self.ctx.give(*[names.EXTRA_LIFE] * 3)
        await self.settle()
        await self.poll(3)
        self.assertEqual(self.e(c.E_LIVES), 2)

    async def test_clamped_and_keeps_the_hit_flag(self) -> None:
        await self.settle()
        self.player(c.P_HP, 0x80 | 0x1C)
        self.ctx.give(names.LARGE_LIFE_ENERGY)
        await self.poll()
        self.assertEqual(self.p(c.P_HP), 0x80 | 0x20)

    async def test_waits_for_a_stage(self) -> None:
        await self.settle()
        self.player(c.P_HP, 5)
        self.engine(c.E_STATE, c.STATE_STAGE_SELECT)
        self.ctx.give(names.SMALL_LIFE_ENERGY, names.EXTRA_LIFE)
        await self.poll(4)
        self.assertEqual((self.p(c.P_HP), self.e(c.E_LIVES)), (5, 2))
        self.engine(c.E_STATE, c.STATE_STAGE)
        await self.poll()
        self.assertEqual((self.p(c.P_HP), self.e(c.E_LIVES)), (9, 3))

    async def test_a_failed_write_is_retried(self) -> None:
        await self.settle()
        self.player(c.P_HP, 5)
        self.ctx.give(names.SMALL_LIFE_ENERGY)
        self.fail_guards = True
        await self.poll(3)
        self.assertEqual(self.p(c.P_HP), 5)
        self.fail_guards = False
        await self.poll(3)
        self.assertEqual(self.p(c.P_HP), 9)

    async def test_lives_above_the_cap_are_banked(self) -> None:
        await self.settle()
        self.engine(c.E_LIVES, 8)
        self.ctx.give(*[names.EXTRA_LIFE] * 3)
        await self.poll()
        self.assertEqual(self.e(c.E_LIVES), 9)
        self.engine(c.E_LIVES, 5)
        await self.poll()
        self.assertEqual(self.e(c.E_LIVES), 7)

    async def test_weapon_energy(self) -> None:
        await self.settle()
        self.ctx.give(names.FROST_TOWER, names.RISING_FIRE)
        await self.poll()
        self.player(c.P_ENERGY + 2, 0x10)
        self.player(c.P_ENERGY + 4, 0x08)
        self.player(c.P_ENERGY + 5, 0x00)               # not owned
        self.ctx.give(names.LARGE_WEAPON_ENERGY)
        await self.poll()
        self.assertEqual((self.p(c.P_ENERGY + 2), self.p(c.P_ENERGY + 4), self.p(c.P_ENERGY + 5)),
                         (0x10, 0x18, 0))
        self.player(c.P_WEAPON, 2)
        self.ctx.give(names.LARGE_WEAPON_ENERGY, names.LARGE_WEAPON_ENERGY, names.LARGE_WEAPON_ENERGY)
        await self.poll()
        self.assertEqual(self.p(c.P_ENERGY + 2), 0x30)


class TestHeldChecks(ClientTest):
    async def test_a_foreign_looking_save_is_held_until_a_new_check(self) -> None:
        self.engine(c.E_KILLS, 0x03)
        with self.assertLogs("Client", "WARNING"):
            await self.poll(4)
        self.assertFalse(self.ctx.checked_locations)
        # a restart must not let them out
        self.client = c.MMX4Client()
        await self.poll(4)
        self.assertFalse(self.ctx.checked_locations)
        self.engine(c.E_KILLS, 0x07)
        await self.poll()
        self.assertEqual(self.ctx.checked, {*INTRO, *map(names.boss_location, names.STAGES[:3])})

    async def test_nothing_is_sent_before_the_server_answers(self) -> None:
        self.ctx.set_notify = lambda *keys: None
        self.engine(c.E_KILLS, 0x03)
        self.ctx.give(names.SUB_TANK)
        await self.poll(4)
        self.assertFalse(self.ctx.checked_locations)
        self.assertEqual(self.e(c.E_TANKS), 0x10)       # items do not have to wait


class TestGoal(ClientTest):
    async def test_the_ending(self) -> None:
        self.engine(c.E_STATE, c.STATE_ENDING)
        await self.poll()
        self.assertFalse(self.ctx.sent)
        self.engine(c.E_STAGE, 0xC)
        await self.poll(3)
        self.assertEqual(self.ctx.sent, [{"cmd": "StatusUpdate", "status": ClientStatus.CLIENT_GOAL}])


class TestDeathLink(ClientTest):
    options = {"death_link": 1}

    def bounce(self, source: str) -> None:
        self.client.on_package(self.ctx, "Bounced", {"tags": ["DeathLink"], "data": {"source": source}})

    async def test_send_once_per_death(self) -> None:
        await self.poll()
        for _ in range(2):
            self.player(c.P_STATE, c.PLAYER_DEAD)
            await self.poll(4)
            self.player(c.P_STATE, c.PLAYER_NORMAL)
            await self.poll()
        self.assertEqual(self.ctx.deaths, ["X was destroyed."] * 2)

    async def test_receive_does_not_echo(self) -> None:
        await self.poll()
        self.bounce("Someone")
        await self.poll(1)
        self.assertEqual(self.p(c.P_HP), 0x80)
        self.player(c.P_STATE, c.PLAYER_DEAD)
        await self.poll(3)
        self.assertFalse(self.ctx.deaths)

    async def test_own_death_and_deaths_outside_a_stage_do_nothing(self) -> None:
        await self.poll()
        self.bounce("Me")
        await self.poll()
        self.engine(c.E_STATE, c.STATE_STAGE_SELECT)
        self.bounce("Someone")
        await self.poll()
        self.engine(c.E_STATE, c.STATE_STAGE)
        await self.poll()
        self.assertEqual(self.p(c.P_HP), 0x20)

    async def test_attaching_mid_death_sends_nothing(self) -> None:
        self.player(c.P_STATE, c.PLAYER_DEAD)
        await self.poll(3)
        self.assertFalse(self.ctx.deaths)
