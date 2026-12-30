"""The .apx4 patch file, and turning it into a playable disc."""
import json
import logging
import os
import shutil
import zipfile
from typing import TYPE_CHECKING, Any

import Utils
from worlds.Files import APAutoPatchInterface

from . import disc, names

if TYPE_CHECKING:
    from . import MMX4World

logger = logging.getLogger("Patch")


def base_image_path() -> str:
    from . import MMX4World
    path = MMX4World.settings.rom_file
    return path if os.path.exists(path) else Utils.user_path(path)


def write_disc(source: str, target_bin: str, seed: disc.SeedData) -> list[int]:
    """Copy the original image to `target_bin` with this seed's edits applied.

    Works on a copy on disk rather than in memory, and only gives it its final
    name once it is complete, so a failure never leaves a half-made disc behind.
    """
    with open(source, "rb") as image:
        exe_lba = disc.find_exe(image)
    edits = disc.build_edits(seed)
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
        source = base_image_path()
        try:
            write_disc(source, stem + ".bin", self.seed)
        except disc.WrongImage as error:
            raise ValueError(
                f"Cannot patch {source}\n\n{error}\n\nTo choose another file, edit `rom_file` under "
                f"`mmx4_ap_options` in host.yaml.") from error
        with open(stem + ".cue", "w", newline="\n") as cue:
            cue.write(f'FILE "{os.path.basename(stem)}.bin" BINARY\n'
                      f"  TRACK 01 MODE2/2352\n"
                      f"    INDEX 01 00:00:00\n")


# YAML toggle -> the disc edits it switches on.
DISC_OPTIONS = ("exit_stage_anytime", "stage_unlocks")


def seed_data(world: "MMX4World") -> disc.SeedData:
    return disc.SeedData(
        identity=disc.seed_identity(world.multiworld.seed_name, world.player).hex(),
        options=[o for o in DISC_OPTIONS if getattr(world.options, o)],
        pickupsanity=bool(world.options.pickupsanity),
        starting_access=(names.STAGE_BIT[world.starting_stage] if world.starting_stage
                         else disc.ALL_STAGES))
