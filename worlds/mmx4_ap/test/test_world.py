import itertools
import unittest

from .. import MMX4World, names, rules
from ..items import BASE_ID, item_table, pool_for
from ..locations import location_table, locations_for
from ..pickups import PICKUPS, WALRUS_UPPER_ROUTE, pickup_checks
from . import MMX4TestBase

WALRUS_EX = names.tank_location(names.WALRUS, names.EX_TANK)
DRAGOON_HEART = names.heart_location(names.DRAGOON)


class TestTables(unittest.TestCase):
    def test_ids_are_unique_and_in_this_worlds_range(self) -> None:
        for table in (location_table, {n: d.code for n, d in item_table.items()}):
            self.assertEqual(len(set(table.values())), len(table))
            self.assertTrue(all(BASE_ID <= code < BASE_ID + 10000 for code in table.values()))

    def test_published_ids_do_not_move(self) -> None:
        expected = {
            names.INTRO_CLEAR: 0, "Web Spider - Boss Defeated": 100, "Web Spider - Armor Capsule": 102,
            "Frost Walrus - W Tank": 113, "Frost Walrus - EX Tank": 114, "Magma Dragoon - Armor Capsule": 132,
            "Storm Owl - Armor Capsule (Plasma Shot)": 164, "Slash Beast - Rematch": 176,
            names.COLONEL_1: 180, names.GENERAL: 184, "Web Spider - Large Life Energy": 203,
            "Final Weapon 2 - Large Life Energy 3": 239}
        for name, offset in expected.items():
            self.assertEqual(location_table[name], BASE_ID + offset, name)
        for name, offset in {names.LIGHTNING_WEB: 0, names.TWIN_SLASHER: 7, names.ARMOR_HELMET: 10,
                             names.ARMOR_LEGS: 14, names.HEART_TANK: 20, names.EX_TANK: 23,
                             names.EXTRA_LIFE: 74, "Slash Beast Access Codes": 87}.items():
            self.assertEqual(item_table[name].code, BASE_ID + offset, name)

    def test_location_counts(self) -> None:
        self.assertEqual(len(locations_for(names.X, False, False)), 30)
        self.assertEqual(len(locations_for(names.ZERO, False, False)), 29)
        self.assertEqual(len(pickup_checks(names.X)), 36)
        self.assertEqual(len(pickup_checks(names.ZERO)), 37)
        self.assertEqual(len(WALRUS_UPPER_ROUTE), 11)

    def test_pickup_order_is_the_disc_table_order(self) -> None:
        addresses = [p.address for p in PICKUPS]
        self.assertEqual(addresses, sorted(addresses))
        self.assertEqual(len(addresses), 40)

    def test_every_rule_names_real_things(self) -> None:
        for character, table in rules.RULES.items():
            usable = set(pool_for(character, []))
            for location, alternatives in table.items():
                self.assertTrue(location in location_table or location == names.VICTORY, location)
                self.assertTrue(alternatives, location)
                for option in alternatives:
                    self.assertLessEqual(option, usable, f"{location}: {names.CHARACTER_NAME[character]}")


class TestCapacity(unittest.TestCase):
    def test_every_option_mix_fits(self) -> None:
        for character, pickups, rematches, unlocks in itertools.product((0, 1), repeat=4):
            with self.subTest(character=character, pickups=pickups, rematches=rematches, unlocks=unlocks):
                pool = pool_for(character, names.STAGES[1:] if unlocks else [])
                room = locations_for(character, bool(rematches), bool(pickups))
                short = len(pool) - len(room)
                if (character, pickups, rematches, unlocks) == (names.X, 0, 0, 1):
                    self.assertEqual(short, 2)      # generate_early turns the rematches on
                else:
                    self.assertLessEqual(short, 0)


class TestX(MMX4TestBase):
    options = {"character": "x", "pickupsanity": True, "rematch_checks": True}

    def test_items_fill_the_locations_exactly(self) -> None:
        self.assertEqual(len(self.multiworld.itempool),
                         len(self.multiworld.get_unfilled_locations(self.player)))

    def test_ex_tank_and_owl_capsules(self) -> None:
        self.assertAccessDependency([WALRUS_EX, names.CAPSULE_STOCK, names.CAPSULE_PLASMA],
                                    [[names.LIGHTNING_WEB]], only_check_listed=True)

    def test_body_capsule_needs_a_charge(self) -> None:
        self.assertFalse(self.can_reach_location(names.CAPSULE_BODY))
        self.collect_by_name(names.TWIN_SLASHER)
        self.assertFalse(self.can_reach_location(names.CAPSULE_BODY))
        self.collect_by_name(names.ARMOR_PLASMA)
        self.assertTrue(self.can_reach_location(names.CAPSULE_BODY))

    def test_legs_or_lightning_web(self) -> None:
        for item in (names.ARMOR_LEGS, names.LIGHTNING_WEB):
            with self.subTest(item):
                got = self.get_items_by_name(item)
                self.assertFalse(self.can_reach_location(DRAGOON_HEART))
                self.collect(got)
                for location in (DRAGOON_HEART, *WALRUS_UPPER_ROUTE):
                    self.assertTrue(self.can_reach_location(location), location)
                self.remove(got)

    def test_free_from_the_start(self) -> None:
        for location in (names.INTRO_CLEAR, names.COLONEL_1, names.CAPSULE_LEGS,
                         *map(names.boss_location, names.STAGES),
                         names.heart_location(names.MUSHROOM), names.heart_location(names.OWL),
                         names.heart_location(names.BEAST), names.heart_location(names.STINGRAY),
                         names.tank_location(names.STINGRAY, names.SUB_TANK),
                         names.tank_location(names.WALRUS, names.W_TANK)):
            self.assertTrue(self.can_reach_location(location), location)

    def test_final_stages_need_every_weapon(self) -> None:
        for location in (names.COLONEL_2, names.DOUBLE, names.GENERAL,
                         names.rematch_location(names.BEAST), names.VICTORY):
            self.assertFalse(self.can_reach_location(location), location)
        self.collect_by_name(names.WEAPONS[:-1])
        self.assertFalse(self.can_reach_location(names.COLONEL_2))
        self.collect_by_name(names.WEAPONS[-1])
        for location in (names.COLONEL_2, names.GENERAL, names.rematch_location(names.BEAST)):
            self.assertTrue(self.can_reach_location(location), location)
        self.assertBeatable(True)

    def test_no_zero_content(self) -> None:
        present = {l.name for l in self.world.get_locations()}
        self.assertNotIn(names.IRIS, present)
        self.assertNotIn("Cyber Peacock - 1-UP", present)


class TestZero(MMX4TestBase):
    options = {"character": "zero", "pickupsanity": True, "rematch_checks": True}

    def test_items_fill_the_locations_exactly(self) -> None:
        self.assertEqual(len(self.multiworld.itempool),
                         len(self.multiworld.get_unfilled_locations(self.player)))

    def test_no_armor_but_all_five_capsules(self) -> None:
        self.assertFalse(self.get_items_by_name(names.ARMOR_PARTS))
        present = {l.name for l in self.world.get_locations()}
        self.assertLessEqual(set(names.CAPSULES), present)
        self.assertIn(names.IRIS, present)
        self.assertIn("Cyber Peacock - 1-UP", present)
        self.assertNotIn(names.COLONEL_1, present)
        self.assertNotIn(names.DOUBLE, present)

    def test_double_jump_places(self) -> None:
        places = [WALRUS_EX, names.CAPSULE_STOCK, names.CAPSULE_PLASMA, names.CAPSULE_HELMET,
                  "Cyber Peacock - 1-UP", *WALRUS_UPPER_ROUTE]
        self.assertAccessDependency(places, [[names.SOUL_BODY]], only_check_listed=True)

    def test_lightning_web_does_nothing_for_him(self) -> None:
        self.collect_by_name(names.LIGHTNING_WEB)
        for location in (WALRUS_EX, DRAGOON_HEART, names.CAPSULE_STOCK):
            self.assertFalse(self.can_reach_location(location), location)

    def test_body_capsule_and_dragoon_heart(self) -> None:
        self.assertAccessDependency([names.CAPSULE_BODY], [[names.TWIN_SLASHER]], only_check_listed=True)
        self.collect_by_name(names.GROUND_HUNTER)
        self.assertTrue(self.can_reach_location(DRAGOON_HEART))


class TestStageUnlocksX(MMX4TestBase):
    options = {"character": "x", "stage_unlocks": True}

    def test_rematches_make_room(self) -> None:
        self.assertTrue(self.world.options.rematch_checks)
        self.assertEqual(len(self.multiworld.itempool),
                         len(self.multiworld.get_unfilled_locations(self.player)))

    def test_one_stage_is_open(self) -> None:
        opened = [s for s in names.STAGES if self.can_reach_location(names.boss_location(s))]
        self.assertEqual(opened, [self.world.starting_stage])
        self.assertEqual([i.name for i in self.multiworld.precollected_items[self.player]],
                         [names.access_item(self.world.starting_stage)])

    def test_memorial_hall_after_any_four(self) -> None:
        locked = [names.access_item(s) for s in names.STAGES if s != self.world.starting_stage]
        self.collect_by_name(locked[:2])
        self.assertFalse(self.can_reach_location(names.COLONEL_1))
        self.collect_by_name(locked[5])
        self.assertTrue(self.can_reach_location(names.COLONEL_1))

    def test_final_stages_need_every_code(self) -> None:
        self.collect_by_name(names.WEAPONS)
        self.assertFalse(self.can_reach_location(names.COLONEL_2))
        self.collect_by_name(names.ACCESS_ITEMS)
        self.assertBeatable(True)


class TestStageUnlocksZero(MMX4TestBase):
    options = {"character": "zero", "stage_unlocks": True}

    def test_fits_without_help(self) -> None:
        self.assertFalse(self.world.options.rematch_checks)
        self.assertEqual(len(self.multiworld.itempool),
                         len(self.multiworld.get_unfilled_locations(self.player)))


class TestWorldInfo(unittest.TestCase):
    def test_client_floor_matches_the_manifest(self) -> None:
        import json
        import pkgutil
        manifest = json.loads(pkgutil.get_data(MMX4World.__module__, "archipelago.json"))
        self.assertEqual(manifest["game"], names.GAME)
        self.assertEqual(tuple(map(int, manifest["minimum_ap_version"].split("."))),
                         MMX4World.required_client_version)
