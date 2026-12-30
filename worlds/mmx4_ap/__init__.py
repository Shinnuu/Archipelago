"""Archipelago world for Mega Man X4 (PS1, NTSC-U, SLUS-00561).

Built on the Mega Man X5 and X6 worlds, which share its platform and client
design. Research lives in the private mmx4-ap-research repo.
"""
import logging
import os
from typing import Any, ClassVar

import settings
from BaseClasses import CollectionState, Region, Tutorial
from worlds.AutoWorld import WebWorld, World

from . import disc, names, palettes, rules
from .client import MMX4Client  # noqa: F401  (importing it registers the client)
from .items import MMX4Item, item_groups, item_table, pool_for
from .locations import (MMX4Location, location_groups, location_stage, location_table,
                        locations_for)
from .options import OPTION_GROUPS, RANDOMIZED_OPTIONS, MMX4Options
from .Rom import MMX4Patch, seed_data


class MMX4Settings(settings.Group):
    class RomFile(settings.UserFilePath):
        """Your Mega Man X4 (USA) disc image: the large .bin file, raw 2352-byte sectors."""
        description = "Mega Man X4 (USA) disc image (.bin)"

        @classmethod
        def validate(cls, path: str) -> None:
            with open(path, "rb") as image:
                disc.find_exe(image)

    rom_file: RomFile = RomFile("Megaman X4.bin")

    # A colour named here beats the one in the YAML, so it can be changed by
    # patching again without a new seed. "unset" leaves the YAML in charge.
    x_palette: str = palettes.UNSET
    zero_palette: str = palettes.UNSET
    ultimate_palette: str = palettes.UNSET


class MMX4Web(WebWorld):
    theme = "ice"
    option_groups = OPTION_GROUPS
    bug_report_page = "https://github.com/Shinnuu/Archipelago/issues"
    tutorials = [Tutorial(
        "Multiworld Setup Guide",
        "A guide to playing Mega Man X4 with Archipelago.",
        "English",
        "setup_en.md",
        "setup/en",
        ["Shinnuu"],
    )]


class MMX4World(World):
    """
    Mega Man X4 (PlayStation, 1997) splits X and Zero into two full campaigns against the
    Repliforce. Pick one per seed and hunt down eight Mavericks, their weapons, and the armor
    capsules, tanks and Heart Tanks hidden in their stages before facing Sigma.
    """
    game = names.GAME
    web = MMX4Web()

    options_dataclass = MMX4Options
    options: MMX4Options

    settings: ClassVar[MMX4Settings]
    settings_key = "mmx4_ap_options"

    item_name_to_id = {name: data.code for name, data in item_table.items()}
    location_name_to_id = location_table
    item_name_groups = item_groups
    location_name_groups = location_groups

    # The oldest PUBLISHED client this works with. The server enforces it, so it
    # must never be this checkout's own development version.
    required_client_version = (0, 6, 7)

    # The one Maverick stage open at the start under stage_unlocks, else None.
    starting_stage: str | None = None

    @property
    def character(self) -> int:
        return self.options.character.value

    @property
    def _locked_stages(self) -> list[str]:
        return [s for s in names.STAGES if s != self.starting_stage] if self.starting_stage else []

    def _pool(self) -> list[str]:
        return pool_for(self.character, self._locked_stages, bool(self.options.secret_armors_in_pool))

    def _locations(self) -> list[str]:
        return locations_for(self.character, bool(self.options.rematch_checks),
                             bool(self.options.pickupsanity))

    def _roll_options(self) -> None:
        for name in RANDOMIZED_OPTIONS:
            option = getattr(self.options, name)
            option.value = self.random.choice(sorted(set(type(option).options.values())))
        logging.info("MMX4 (%s): randomize_options picked %s", self.player_name, ", ".join(
            f"{name}={getattr(self.options, name).current_key}" for name in RANDOMIZED_OPTIONS))

    def generate_early(self) -> None:
        if self.options.randomize_options:
            self._roll_options()
        if self.options.stage_unlocks:
            self.starting_stage = self.random.choice(names.STAGES)
        # Items with no location to go to are dropped without an error, so make
        # room here. Only X with stage_unlocks and neither location option comes up
        # short, and the rematches cover it.
        if len(self._pool()) > len(self._locations()):
            self.options.rematch_checks.value = 1
            logging.info("MMX4 (%s): stage_unlocks needs more locations, so rematch_checks was "
                         "turned on.", self.player_name)
        assert len(self._pool()) <= len(self._locations())

    def create_item(self, name: str) -> MMX4Item:
        data = item_table[name]
        return MMX4Item(name, data.classification, data.code, self.player)

    def create_regions(self) -> None:
        def region(name: str) -> Region:
            new = Region(name, self.player, self.multiworld)
            self.multiworld.regions.append(new)
            return new

        menu = region("Menu")
        intro = region(names.INTRO)
        stage_select = region("Stage Select")
        menu.connect(intro)
        intro.connect(stage_select)
        for stage in names.STAGES:
            stage_select.connect(region(stage))
        if self.character == names.X:           # for Zero it is only a video
            stage_select.connect(region(names.MEMORIAL_HALL))
        # Played in a fixed order, and leaving one half-done loses nothing.
        space_port = region(names.SPACE_PORT)
        final_1 = region(names.FINAL_WEAPON_1)
        final_2 = region(names.FINAL_WEAPON_2)
        stage_select.connect(space_port)
        space_port.connect(final_1)
        final_1.connect(final_2)

        for name in self._locations():
            self.get_region(location_stage[name]).add_locations(
                {name: location_table[name]}, MMX4Location)
        final_2.add_event(names.VICTORY, names.VICTORY, location_type=MMX4Location,
                          item_type=MMX4Item)

    def create_items(self) -> None:
        if self.starting_stage:
            self.push_precollected(self.create_item(names.access_item(self.starting_stage)))
        pool = self._pool()
        room = len(self.multiworld.get_unfilled_locations(self.player))
        pool += [self.get_filler_item_name() for _ in range(room - len(pool))]
        self.multiworld.itempool += [self.create_item(name) for name in pool]

    def set_rules(self) -> None:
        player = self.player

        def needs(alternatives: rules.Alternatives):
            return lambda state: any(state.has_all(option, player) for option in alternatives)

        present = {location.name for location in self.get_locations()}
        for name, alternatives in rules.RULES[self.character].items():
            if name in present:
                self.get_location(name).access_rule = needs(alternatives)

        # The final stages open once all eight Mavericks are beaten. Asking for
        # all eight weapons as well is stricter than the game, on purpose and as
        # in X5 and X6: it keeps the last stretch from opening on nothing.
        endgame = set(names.WEAPONS)
        if self.starting_stage:
            for stage in names.STAGES:
                codes = names.access_item(stage)
                self.get_entrance(f"Stage Select -> {stage}").access_rule = \
                    lambda state, codes=codes: state.has(codes, player)
            endgame |= set(names.ACCESS_ITEMS)
            if self.character == names.X:
                # The game sends X here after his fourth Maverick, whichever four.
                def four_stages(state: CollectionState) -> bool:
                    return state.has_from_list_unique(names.ACCESS_ITEMS, player, 4)
                self.get_entrance(f"Stage Select -> {names.MEMORIAL_HALL}").access_rule = four_stages
        self.get_entrance(f"Stage Select -> {names.SPACE_PORT}").access_rule = \
            lambda state: state.has_all(endgame, player)

        self.multiworld.completion_condition[player] = \
            lambda state: state.has(names.VICTORY, player)

    def generate_output(self, output_directory: str) -> None:
        patch = MMX4Patch(player=self.player, player_name=self.player_name)
        patch.seed = seed_data(self)
        patch.write(os.path.join(
            output_directory,
            self.multiworld.get_out_file_name_base(self.player) + patch.patch_file_ending))

    def get_filler_item_name(self) -> str:
        filler, weights = zip(*names.FILLER_WEIGHTS)
        return self.random.choices(filler, weights=weights)[0]

    def fill_slot_data(self) -> dict[str, Any]:
        return self.options.as_dict("character", "pickupsanity", "rematch_checks", "stage_unlocks",
                                    "exit_stage_anytime", "secret_armors_in_pool", "starting_hp",
                                    "heart_tank_value", "death_link")
