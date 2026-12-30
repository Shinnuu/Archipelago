from BaseClasses import Location

from . import names
from .items import BASE_ID
from .pickups import PICKUPS, pickup_checks


class MMX4Location(Location):
    game = names.GAME


# Append only, never reorder: a moved id mis-credits checks on existing seeds.
#   +0          intro clear
#   +100..179   per-stage blocks of 10, in names.STAGES order: boss, Heart Tank,
#               capsule, tank, second capsule or tank, (free), rematch
#   +180..184   endgame bosses, in names.ENDGAME_LOCATIONS order
#   +203..239   loose pickups, +200 + their index on the disc
location_table: dict[str, int] = {names.INTRO_CLEAR: BASE_ID}
location_stage: dict[str, str] = {names.INTRO_CLEAR: names.INTRO}


def _add(name: str, offset: int, stage: str) -> None:
    location_table[name] = BASE_ID + offset
    location_stage[name] = stage


for _i, _stage in enumerate(names.STAGES):
    _base = 100 + 10 * _i
    _add(names.boss_location(_stage), _base, _stage)
    _add(names.heart_location(_stage), _base + 1, _stage)
    _add(names.rematch_location(_stage), _base + 6, names.FINAL_WEAPON_2)
for _name, _slot in ((names.CAPSULE_LEGS, 2), (names.CAPSULE_BODY, 2), (names.CAPSULE_HELMET, 2),
                     (names.CAPSULE_STOCK, 2), (names.CAPSULE_PLASMA, 4)):
    _stage = names.CAPSULE_STAGE[names.CAPSULES.index(_name)]
    _add(_name, 100 + 10 * names.STAGES.index(_stage) + _slot, _stage)
for (_stage, _tank, _bit), _slot in zip(names.TANKS, (3, 4, 3, 3)):
    _add(names.tank_location(_stage, _tank), 100 + 10 * names.STAGES.index(_stage) + _slot, _stage)
for _i, (_name, _stage) in enumerate(zip(names.ENDGAME_LOCATIONS, (
        names.MEMORIAL_HALL, names.SPACE_PORT, names.FINAL_WEAPON_1,
        names.FINAL_WEAPON_1, names.FINAL_WEAPON_1))):
    _add(_name, 180 + _i, _stage)
for _p in PICKUPS:
    if _p.location is not None:
        _add(_p.location, 200 + _p.index, _p.stage)


def locations_for(character: int, rematch_checks: bool, pickupsanity: bool) -> list[str]:
    """Every location a seed with these options has."""
    out = [names.INTRO_CLEAR]
    for stage in names.STAGES:
        out += [names.boss_location(stage), names.heart_location(stage)]
    out += names.CAPSULES
    out += [names.tank_location(stage, tank) for stage, tank, _bit in names.TANKS]
    if character == names.X:
        out += [names.COLONEL_1, names.COLONEL_2, names.DOUBLE, names.GENERAL]
    else:
        out += [names.COLONEL_2, names.IRIS, names.GENERAL]
    if rematch_checks:
        out += [names.rematch_location(stage) for stage in names.STAGES]
    if pickupsanity:
        out += [p.location for p in pickup_checks(character)]
    return out


location_groups = {
    "Bosses": {names.boss_location(s) for s in names.STAGES},
    "Heart Tanks": {names.heart_location(s) for s in names.STAGES},
    "Armor Capsules": set(names.CAPSULES),
    "Tanks": {names.tank_location(s, t) for s, t, _b in names.TANKS},
    "Endgame Bosses": set(names.ENDGAME_LOCATIONS),
    "Rematches": {names.rematch_location(s) for s in names.STAGES},
    "Pickups": {p.location for p in PICKUPS if p.location is not None},
    **{stage: {n for n, s in location_stage.items() if s == stage} for stage in names.STAGES},
}
