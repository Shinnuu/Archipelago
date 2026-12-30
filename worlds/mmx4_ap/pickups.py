"""The 40 loose energy and 1-UP pickups placed in the stages, read from the disc.

THE ORDER IS A CONTRACT. It is the order of the pickup table in the AP block on
the disc, the index of each pickup's record and mode byte, and the location id
(BASE_ID + 200 + index). Append only.

Energy dropped by enemies has no placement record and is not here. The intro
cannot be replayed, so its three stay ordinary pickups.
"""
from typing import NamedTuple

from . import names
from .names import (BEAST, DRAGOON, FINAL_WEAPON_1, FINAL_WEAPON_2, INTRO, MUSHROOM,
                    OWL, PEACOCK, SPACE_PORT, SPIDER, STINGRAY, WALRUS)

SMALL_LIFE, LARGE_LIFE, SMALL_WEAPON, LARGE_WEAPON, ONE_UP, FULL_LIFE, FULL_WEAPON = range(7)
KIND_NAME = {
    LARGE_LIFE: "Large Life Energy",
    LARGE_WEAPON: "Large Weapon Energy",
    ONE_UP: "1-UP",
    FULL_LIFE: "Full Life Energy",
    FULL_WEAPON: "Full Weapon Energy",
}

# (placement record address, stage, kind)
_PLACED = [
    (0x800F4D30, INTRO, LARGE_LIFE),
    (0x800F4D38, INTRO, ONE_UP),
    (0x800F4D40, INTRO, FULL_LIFE),
    (0x800F52B0, SPIDER, LARGE_LIFE),
    (0x800F52C0, SPIDER, FULL_LIFE),
    (0x800F5660, WALRUS, ONE_UP),
    (0x800F5668, WALRUS, ONE_UP),
    (0x800F5678, WALRUS, FULL_LIFE),
    (0x800F5680, WALRUS, LARGE_LIFE),
    (0x800F5688, WALRUS, LARGE_LIFE),
    (0x800F5690, WALRUS, LARGE_LIFE),
    (0x800F5698, WALRUS, LARGE_LIFE),
    (0x800F56A0, WALRUS, LARGE_LIFE),
    (0x800F56A8, WALRUS, LARGE_LIFE),
    (0x800F56B0, WALRUS, LARGE_LIFE),
    (0x800F56B8, WALRUS, LARGE_LIFE),
    (0x800F56C0, WALRUS, LARGE_WEAPON),
    (0x800F56C8, WALRUS, LARGE_WEAPON),
    (0x800F5868, WALRUS, FULL_WEAPON),
    (0x800F6328, MUSHROOM, LARGE_LIFE),
    (0x800F6330, MUSHROOM, LARGE_WEAPON),
    (0x800F66B4, DRAGOON, LARGE_LIFE),
    (0x800F66BC, DRAGOON, LARGE_LIFE),
    (0x800F685C, DRAGOON, LARGE_LIFE),
    (0x800F6EA0, STINGRAY, FULL_LIFE),
    (0x800F7448, PEACOCK, ONE_UP),
    (0x800F7700, OWL, LARGE_LIFE),
    (0x800F7978, OWL, FULL_LIFE),
    (0x800F7D44, BEAST, FULL_LIFE),
    (0x800F83A4, SPACE_PORT, FULL_LIFE),
    (0x800F855C, FINAL_WEAPON_1, FULL_LIFE),
    (0x800F8564, FINAL_WEAPON_1, FULL_LIFE),
    (0x800F86CC, FINAL_WEAPON_1, LARGE_LIFE),
    (0x800F87E0, FINAL_WEAPON_2, FULL_LIFE),
    (0x800F87E8, FINAL_WEAPON_2, LARGE_LIFE),
    (0x800F87F0, FINAL_WEAPON_2, LARGE_LIFE),
    (0x800F87F8, FINAL_WEAPON_2, LARGE_WEAPON),
    (0x800F8910, FINAL_WEAPON_2, FULL_LIFE),
    (0x800F8918, FINAL_WEAPON_2, FULL_WEAPON),
    (0x800F8920, FINAL_WEAPON_2, LARGE_LIFE),
]

# Cyber Peacock's first trial rewards Zero with a 1-UP and X with the Heart Tank.
ZERO_ONLY = {0x800F7448}


class Pickup(NamedTuple):
    index: int
    address: int
    stage: str
    kind: int
    location: str | None        # None: not a check (the intro)


def _build() -> list[Pickup]:
    totals: dict[tuple[str, int], int] = {}
    for _address, stage, kind in _PLACED:
        totals[stage, kind] = totals.get((stage, kind), 0) + 1
    seen: dict[tuple[str, int], int] = {}
    out = []
    for index, (address, stage, kind) in enumerate(_PLACED):
        name = None
        if stage != names.INTRO:
            seen[stage, kind] = seen.get((stage, kind), 0) + 1
            name = f"{stage} - {KIND_NAME[kind]}"
            if totals[stage, kind] > 1:
                name += f" {seen[stage, kind]}"
        out.append(Pickup(index, address, stage, kind, name))
    return out


PICKUPS = _build()
PICKUP_BY_ADDRESS = {p.address: p for p in PICKUPS}

# The run of energy along the top of Frost Walrus's opening.
WALRUS_UPPER_ROUTE = [PICKUP_BY_ADDRESS[a].location
                      for a in (0x800F5660, *range(0x800F5680, 0x800F56D0, 8))]


def pickup_checks(character: int) -> list[Pickup]:
    """The pickups that are locations for this character."""
    return [p for p in PICKUPS if p.location is not None
            and (character == names.ZERO or p.address not in ZERO_ONLY)]
