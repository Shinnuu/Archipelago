"""What each location needs, per character.

`Reference/mmx4-logic.md` in the research repo is the authority, with a source
for every line. Where sources differ the stricter reading is used: too strict
only narrows placement, too loose strands a seed.

Each value is a list of alternatives; an alternative is the set of items that
together open the location. A location not listed needs nothing beyond reaching
its stage.
"""
from . import names
from .names import (ARMOR_LEGS, ARMOR_PLASMA, ARMOR_STOCK, GROUND_HUNTER, LIGHTNING_WEB,
                    RISING_FIRE, SOUL_BODY, TWIN_SLASHER)
from .pickups import PICKUP_BY_ADDRESS, WALRUS_UPPER_ROUTE

Alternatives = list[set[str]]

_BOTH: dict[str, Alternatives] = {
    # Behind a tree and a boulder that only Rising Fire or Ryuenjin breaks.
    names.heart_location(names.SPIDER): [{RISING_FIRE}],
    names.heart_location(names.WALRUS): [{RISING_FIRE}],
    # Peacock's rewards need an S rank, which is a time limit. Soul Body is what
    # makes that comfortable.
    names.heart_location(names.PEACOCK): [{SOUL_BODY}],
    names.tank_location(names.PEACOCK, names.SUB_TANK): [{SOUL_BODY}],
    names.CAPSULE_HELMET: [{SOUL_BODY}],
    PICKUP_BY_ADDRESS[0x800F7448].location: [{SOUL_BODY}],
    # Past Sigma's first form, which only Rising Fire or Ryuenjin hurts.
    PICKUP_BY_ADDRESS[0x800F8920].location: [{RISING_FIRE}],
    names.VICTORY: [{RISING_FIRE}],
}

RULES: dict[int, dict[str, Alternatives]] = {
    names.X: {
        **_BOTH,
        names.tank_location(names.WALRUS, names.EX_TANK): [{LIGHTNING_WEB}],
        names.CAPSULE_STOCK: [{LIGHTNING_WEB}],
        names.CAPSULE_PLASMA: [{LIGHTNING_WEB}],
        # The wall breaks to a CHARGED Twin Slasher, and charging a weapon
        # takes an arm part.
        names.CAPSULE_BODY: [{TWIN_SLASHER, ARMOR_STOCK}, {TWIN_SLASHER, ARMOR_PLASMA}],
        names.heart_location(names.DRAGOON): [{LIGHTNING_WEB}, {ARMOR_LEGS}],
        **{loc: [{LIGHTNING_WEB}, {ARMOR_LEGS}] for loc in WALRUS_UPPER_ROUTE},
    },
    names.ZERO: {
        **_BOTH,
        names.tank_location(names.WALRUS, names.EX_TANK): [{SOUL_BODY}],
        names.CAPSULE_STOCK: [{SOUL_BODY}],
        names.CAPSULE_PLASMA: [{SOUL_BODY}],
        names.CAPSULE_BODY: [{TWIN_SLASHER}],
        names.heart_location(names.DRAGOON): [{SOUL_BODY}, {GROUND_HUNTER}],
        **{loc: [{SOUL_BODY}] for loc in WALRUS_UPPER_ROUTE},
    },
}
