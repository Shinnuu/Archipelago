import itertools
import unittest

from .. import MMX4World, disc, names, palettes, rules, tables
from ..items import BASE_ID, item_table, pool_for
from ..locations import location_table, locations_for
from ..options import OPTION_GROUPS, RANDOMIZED_OPTIONS, MMX4Options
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
            names.INTRO_CLEAR: 0, "Intro Stage - Large Life Energy": 200, "Intro Stage - 1-UP": 201,
            "Intro Stage - Full Life Energy": 202, "Web Spider - Boss Defeated": 100, "Web Spider - Armor Capsule": 102,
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
        self.assertEqual(len(pickup_checks(names.X)), 39)
        self.assertEqual(len(pickup_checks(names.ZERO)), 40)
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
        for character, pickups, rematches, unlocks, armor in itertools.product((0, 1), repeat=5):
            with self.subTest(character=character, pickups=pickups, rematches=rematches, unlocks=unlocks,
                              armor=armor):
                pool = pool_for(character, names.STAGES[1:] if unlocks else [], bool(armor))
                room = locations_for(character, bool(rematches), bool(pickups))
                short = len(pool) - len(room)
                if (character, pickups, rematches, unlocks) == (names.X, 0, 0, 1):
                    self.assertEqual(short, 2 + armor)      # generate_early turns the rematches on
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


class TestSecretArmor(MMX4TestBase):
    options = {"character": "zero", "secret_armors_in_pool": True, "stage_unlocks": True}

    def test_only_his_own(self) -> None:
        self.assertEqual(len(self.get_items_by_name(names.BLACK_ZERO)), 1)
        self.assertFalse(self.get_items_by_name(names.ULTIMATE_ARMOR))


class TestRolls(MMX4TestBase):
    options = {"character": "x", "boss_hp_randomization": "chaotic", "boss_damage": "strong",
               "weapon_damage": "weak", "boss_weaknesses": True, "stage_music": True,
               "secret_armors_in_pool": True}

    def test_everything_rolled_is_in_range(self) -> None:
        from ..Rom import seed_data, shuffled_music
        seed = seed_data(self.world)
        self.assertEqual(set(seed.boss_life), {n for n, b in tables.BOSSES.items() if b.fill_sites})
        self.assertTrue(all(12 <= life <= 120 for life in seed.boss_life.values()))
        self.assertTrue(all(1.2 <= scale <= 2 for scale in seed.boss_attack.values()))
        self.assertTrue(all(0.5 <= scale <= 0.9 for scale in seed.weapon_scale.values()))
        for stage, order in seed.weaknesses.items():
            self.assertEqual(sorted(order), list(range(8)), stage)
        self.assertEqual(sorted(seed.music.values()), sorted(tables.THEMES))
        for _ in range(20):
            for place, theme in shuffled_music(self.world).items():
                self.assertNotEqual(theme, tables.home_theme(place, names.X))
        self.assertLessEqual({"boss_lookups", "boss_attack", "life_bars", "archive_id", "secret_armor"},
                             set(seed.options))

    def test_the_patch_file_carries_it_all(self) -> None:
        import json
        from ..Rom import seed_data
        seed = seed_data(self.world)
        self.assertEqual(disc.SeedData(**json.loads(json.dumps(seed._asdict()))), seed)


class TestPlainSeed(MMX4TestBase):
    options = {"character": "x"}

    def test_defaults_leave_the_numbers_alone(self) -> None:
        from ..Rom import seed_data
        seed = seed_data(self.world)
        self.assertEqual(set(seed.options), {"exit_stage_anytime", "text_skip", "skip_intro_videos"})
        self.assertFalse(seed.boss_life or seed.boss_attack or seed.weapon_scale or seed.weaknesses or seed.music)
        self.assertFalse(seed.pickupsanity or seed.intro_pickups)


class TestIntroPickups(MMX4TestBase):
    options = {"character": "zero", "pickupsanity": True}

    def test_they_are_locations_and_the_disc_is_told(self) -> None:
        from ..Rom import seed_data
        seed = seed_data(self.world)
        self.assertTrue(seed.pickupsanity and seed.intro_pickups)
        for name in ("Large Life Energy", "1-UP", "Full Life Energy"):
            self.assertTrue(self.can_reach_location("Intro Stage - " + name))


class TestLifeBars(unittest.TestCase):
    def test_only_when_life_can_leave_what_the_game_draws(self) -> None:
        from types import SimpleNamespace as S
        from ..Rom import roll_seed
        for start, step, wanted in ((32, 2, False), (40, 1, False), (31, 0, True), (32, 3, True), (48, 0, False),
                                    (49, 0, True)):
            options = S(starting_hp=S(value=start), heart_tank_value=S(value=step), **dict.fromkeys((
                "boss_hp_randomization", "boss_damage", "weapon_damage", "boss_weaknesses", "stage_music",
                "secret_armors_in_pool"), 0), **{f"{name}_palette": S(current_key="vanilla") for name in palettes.TARGETS})
            groups = roll_seed(S(options=options, random=None, character=names.X))["groups"]
            self.assertEqual("life_bars" in groups, wanted, (start, step))


class TestRandomizeOptions(MMX4TestBase):
    options = {"character": "x", "randomize_options": True, "starting_hp": 40}

    def test_it_still_fits_and_keeps_the_dials(self) -> None:
        self.assertEqual(len(self.multiworld.itempool),
                         len(self.multiworld.get_unfilled_locations(self.player)))
        self.assertEqual((self.world.options.starting_hp.value, self.world.options.character.value), (40, 0))
        self.assertLessEqual(set(RANDOMIZED_OPTIONS), set(MMX4Options.type_hints))
        self.assertTrue(OPTION_GROUPS)


class TestWebPages(unittest.TestCase):
    """What Archipelago's website tests ask of a world, without needing Flask."""
    def test_the_guide_and_the_game_page_are_where_the_site_looks(self) -> None:
        import pkgutil
        for tutorial in MMX4World.web.tutorials:
            self.assertTrue(pkgutil.get_data(MMX4World.__module__, f"docs/{tutorial.file_name}"))
        for language in MMX4World.web.game_info_languages:
            self.assertTrue(pkgutil.get_data(MMX4World.__module__, f"docs/{language}_{names.GAME}.md"))

    def test_the_game_page_has_the_right_numbers(self) -> None:
        import pkgutil
        page = pkgutil.get_data(MMX4World.__module__, f"docs/en_{names.GAME}.md").decode()
        rows = {row.split("|")[1].strip(): row.split("|")[2:4] for row in page.splitlines() if row.count("|") == 4}
        for label, count in {
                "Mavericks": 8, "Heart Tanks": 8, "Sub Tanks, W Tank, EX Tank": 4, "Armor capsules": 5, "Rematches (optional)": 8}.items():
            self.assertEqual([int(cell) for cell in rows[label]], [count, count], label)
        for row, cells in {
                "Loose energy and 1-UPs (optional)": [len(pickup_checks(c)) for c in (names.X, names.ZERO)],
                "Colonel, Double or Iris, General": [
                    len(set(locations_for(c, False, False)) & set(names.ENDGAME_LOCATIONS)) for c in (names.X, names.ZERO)]}.items():
            self.assertEqual([int(cell) for cell in rows[row]], cells, row)
        for weapon, technique in names.ZERO_TECHNIQUE.items():
            self.assertIn(f"| {weapon} | {weapon} | {technique}", page)

    def test_every_option_explains_itself(self) -> None:
        for name, option in MMX4Options.type_hints.items():
            self.assertTrue(option.__doc__ and option.display_name, name)
        grouped = {option for group in OPTION_GROUPS for option in group.options}
        ours = {option for option in MMX4Options.type_hints.values() if option.__module__.endswith("mmx4_ap.options")}
        self.assertEqual({o.__name__ for o in ours - grouped}, {"Character"})      # stays at the top


class TestWorldInfo(unittest.TestCase):
    def test_client_floor_matches_the_manifest(self) -> None:
        import json
        import pkgutil
        manifest = json.loads(pkgutil.get_data(MMX4World.__module__, "archipelago.json"))
        self.assertEqual(manifest["game"], names.GAME)
        self.assertEqual(tuple(map(int, manifest["minimum_ap_version"].split("."))),
                         MMX4World.required_client_version)
