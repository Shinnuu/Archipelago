"""The .apx4 patch file, and turning it into a playable disc."""
import json
import logging
import os
import shutil
import zipfile
from typing import TYPE_CHECKING, Any

import settings
import Utils
from Options import Choice
from worlds.Files import APAutoPatchInterface

from . import disc, names, palettes, tables

if TYPE_CHECKING:
    from . import MMX4World

logger = logging.getLogger("Patch")


def base_image_path() -> str:
    from . import MMX4World
    path = MMX4World.settings.rom_file
    return path if os.path.exists(path) else Utils.user_path(path)


def host_palettes() -> dict[str, str]:
    """The colours named in host.yaml, read from the file as it is now: the
    settings object is kept for as long as the Launcher runs."""
    get_settings: Any = settings.get_settings
    kept = getattr(get_settings, "_cache", None)
    try:
        get_settings._cache = None
        group = get_settings().mmx4_ap_options
        return {name: getattr(group, f"{name}_palette") for name in palettes.TARGETS}
    except Exception as error:
        logger.warning("MMX4: could not read the colours in host.yaml (%s); using the seed's.", error)
        return {}
    finally:
        get_settings._cache = kept


def write_disc(source: str, target_bin: str, seed: disc.SeedData) -> list[int]:
    """Copy the original image to `target_bin` with this seed's edits applied.

    Works on a copy on disk rather than in memory, and only gives it its final
    name once it is complete, so a failure never leaves a half-made disc behind.
    """
    with open(source, "rb") as image:
        exe_lba = disc.find_exe(image)
        edits = disc.build_edits(seed, disc.program_reader(image, exe_lba))
    partial = target_bin + ".partial"
    try:
        shutil.copyfile(source, partial)
        with open(partial, "r+b") as image:
            sectors = disc.apply_edits(image, exe_lba, edits)
        os.replace(partial, target_bin)
    finally:
        if os.path.exists(partial):
            os.remove(partial)
    return sectors


class MMX4Patch(APAutoPatchInterface):
    game = names.GAME
    patch_file_ending = ".apx4"
    result_file_ending = ".cue"

    seed: disc.SeedData

    def write_contents(self, opened_zipfile: zipfile.ZipFile) -> None:
        super().write_contents(opened_zipfile)
        opened_zipfile.writestr("seed.json", json.dumps(self.seed._asdict()))

    def read_contents(self, opened_zipfile: zipfile.ZipFile) -> dict[str, Any]:
        manifest = super().read_contents(opened_zipfile)
        self.seed = disc.SeedData(**json.loads(opened_zipfile.read("seed.json")))
        return manifest

    def patch(self, target: str) -> None:
        self.read()
        stem = os.path.splitext(target)[0]
        if os.path.exists(stem + ".bin") and os.path.exists(stem + ".cue"):
            logger.info("The patched disc already exists: %s.cue", stem)
            return
        seed = self.seed._replace(palettes=palettes.settle(
            self.seed.palettes, host_palettes(), self.player_name))
        # Asking for the path can open a file picker, and checks what it is given.
        advice = ("To choose another file, open host.yaml, delete the `rom_file` line under "
                  "`mmx4_ap_options`, save it, and open the patch again.")
        try:
            write_disc(base_image_path(), stem + ".bin", seed)
        except disc.WrongImage as error:
            raise ValueError(f"The Mega Man X4 disc image cannot be used.\n\n{error}\n\n{advice}") from error
        except FileNotFoundError as error:
            raise ValueError(f"No Mega Man X4 disc image was found or chosen.\n\n{advice}") from error
        with open(stem + ".cue", "w", newline="\n") as cue:
            cue.write(f'FILE "{os.path.basename(stem)}.bin" BINARY\n'
                      f"  TRACK 01 MODE2/2352\n"
                      f"    INDEX 01 00:00:00\n")


# YAML toggle -> the disc edits it switches on.
DISC_OPTIONS = ("exit_stage_anytime", "stage_unlocks", "text_skip", "skip_intro_videos")


def shuffled_music(world: "MMX4World") -> dict[str, str]:
    """Deal every theme to one place, none to a place that already plays it."""
    places = list(tables.MUSIC_PLACES)
    while True:                         # about one try in three works
        themes = list(tables.THEMES)
        world.random.shuffle(themes)
        if all(theme != tables.home_theme(place, world.character) for place, theme in zip(places, themes)):
            return dict(zip(places, themes))


def roll_seed(world: "MMX4World") -> dict[str, Any]:
    """Everything the options leave to chance, as plain facts for the patch file."""
    options, random = world.options, world.random
    groups, out = [], {}

    def band(option: Choice, bands: dict[str, tuple[float, float]]) -> tuple[float, float]:
        return bands[option.current_key]

    if options.boss_hp_randomization:
        low, high = band(options.boss_hp_randomization, tables.LIFE_BANDS)
        out["boss_life"] = {name: max(1, min(disc.MAX_LIFE, round(tables.BOSS_LIFE * random.uniform(low, high))))
                            for name, boss in tables.BOSSES.items() if boss.fill_sites}
        groups.append("boss_lookups")
    if options.boss_damage:
        low, high = band(options.boss_damage, tables.SCALE_BANDS)
        out["boss_attack"] = {name: round(random.uniform(low, high), 3) for name in tables.BOSSES}
        groups.append("boss_attack")
    if options.weapon_damage:
        low, high = band(options.weapon_damage, tables.SCALE_BANDS)
        out["weapon_scale"] = {weapon: round(random.uniform(low, high), 3) for weapon in tables.WEAPON_ATTACKS}
    if options.boss_weaknesses:
        slots = range(len(tables.WEAKNESS_SLOTS[world.character]))
        out["weaknesses"] = {stage: random.sample(slots, len(slots)) for stage in names.STAGES}
    if options.stage_music:
        out["music"] = shuffled_music(world)
    # The game's own bars and arithmetic cover 32 to 48 and nothing else.
    life, most = options.starting_hp.value, options.starting_hp.value + 8 * options.heart_tank_value.value
    if options.boss_hp_randomization or life < 32 or most > 48:
        groups.append("life_bars")
    out["palettes"] = {name: getattr(options, f"{name}_palette").current_key
                       for name, target in palettes.TARGETS.items() if target.character == world.character}
    if options.secret_armors_in_pool and world.character == names.X:
        groups += ["archive_id", "secret_armor"]
    return {**out, "groups": groups}


def seed_data(world: "MMX4World") -> disc.SeedData:
    rolled = roll_seed(world)
    return disc.SeedData(
        identity=disc.seed_identity(world.multiworld.seed_name, world.player).hex(),
        options=[o for o in DISC_OPTIONS if getattr(world.options, o)] + rolled.pop("groups"),
        starting_life=world.options.starting_hp.value,
        character=world.character,
        **rolled,
        pickupsanity=bool(world.options.pickupsanity),
        intro_pickups=bool(world.options.pickupsanity),
        starting_access=(names.STAGE_BIT[world.starting_stage] if world.starting_stage
                         else disc.ALL_STAGES))
