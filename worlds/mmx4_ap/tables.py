"""Game data the randomizing options work on. Addresses are in SLUS_005.61."""
from typing import NamedTuple

from . import names

# ---- Bosses ------------------------------------------------------------------
BOSS_LIFE = 48                          # every boss fills to this


class Boss(NamedTuple):
    object_id: int
    fill_sites: tuple[int, ...]         # instructions whose low byte is the full life


# The rematches run the same code, so a Maverick's roll covers both fights.
# Iris and Sigma's last form set their life in more than one way and keep it;
# the intro boss is fought before anything can be done about a bad roll.
BOSSES: dict[str, Boss] = {
    names.SPIDER: Boss(43, (0x80063890,)),
    names.WALRUS: Boss(57, (0x80072C78,)),
    names.MUSHROOM: Boss(61, (0x800795C0,)),
    names.DRAGOON: Boss(65, (0x8007E368,)),
    names.STINGRAY: Boss(56, (0x80070220,)),
    names.PEACOCK: Boss(64, (0x8007C720,)),
    names.OWL: Boss(60, (0x80075C1C,)),
    names.BEAST: Boss(54, (0x8006E3B8,)),
    "Colonel": Boss(69, (0x80086ED0, 0x800873BC)),
    "Double": Boss(73, (0x8008BDE0,)),
    "Iris": Boss(66, ()),
    "General": Boss(75, (0x80090058,)),
    "Sigma": Boss(68, (0x800833FC, 0x80085D50)),
    "Sigma (final)": Boss(74, ()),
}

# ---- Damage ------------------------------------------------------------------
# One table per kind of target: 64 attacks x {reaction, damage}. The wall, gate
# and boulder tables are left out, so nothing that blocks a path changes.
DAMAGE_TABLE_LEN = 128
DAMAGE_TABLES = tuple(sorted({
    *range(0x80105FF0, 0x80106270, 0x80), *range(0x801062F0, 0x80106970, 0x80),
    *range(0x80106974, 0x80107674, 0x80), *range(0x80107678, 0x80107CF8, 0x80),
    *range(0x80107CFC, 0x80107E7C, 0x80), *range(0x80107E84, 0x80108504, 0x80)}))
REACTION_BOUNCE, REACTION_IGNORE = 0xFF, 2
INSTANT_KILL = 0x7F

# A weapon rolls once for every form it has, so a charged shot never comes out
# weaker than the plain one.
WEAPON_ATTACKS: dict[str, tuple[int, ...]] = {
    "X-Buster": (0x00, 0x09, 0x12, 0x13, 0x14, 0x15),
    **{weapon: (1 + i, 0x0A + i) for i, weapon in enumerate(names.WEAPONS)},
    "Nova Strike": (0x16,),
    "Z-Saber": (0x18, 0x19, 0x1A, 0x1B, 0x1C, 0x1E, 0x1F, 0x22),
    names.ZERO_TECHNIQUE[names.TWIN_SLASHER]: (0x1D,),
    names.ZERO_TECHNIQUE[names.LIGHTNING_WEB]: (0x20,),
    names.ZERO_TECHNIQUE[names.FROST_TOWER]: (0x21,),
    names.ZERO_TECHNIQUE[names.RISING_FIRE]: (0x23,),
    names.ZERO_TECHNIQUE[names.AIMING_LASER]: (0x24,),
}

MAVERICK_DAMAGE = {
    names.SPIDER: 0x801075F4, names.WALRUS: 0x80107A78, names.MUSHROOM: 0x80107BF8,
    names.DRAGOON: 0x80107D7C, names.STINGRAY: 0x801079F8, names.PEACOCK: 0x80107CFC,
    names.OWL: 0x80107B78, names.BEAST: 0x801078F8,
}
# What trades places when weaknesses are shuffled, per character. Zero's jump
# slash is left out: some bosses shrug a technique off completely, and he must
# always be able to hit from the air.
WEAKNESS_SLOTS: dict[int, list[tuple[int, ...]]] = {
    names.X: [(1 + i, 0x0A + i) for i in range(8)],
    names.ZERO: [(0x1D,), (0x20,), (0x21,), (0x23,), (0x24,)],
}

SCALE_BANDS = {                         # the same bands as Mega Man X5 and X6
    "weak": (0.50, 0.90), "regular": (0.80, 1.30),
    "strong": (1.20, 2.00), "chaotic": (0.25, 2.50),
}
LIFE_BANDS = {
    "weak": (0.40, 0.80), "regular": (0.70, 1.30),
    "strong": (1.20, 2.00), "chaotic": (0.25, 2.50),
}

# ---- Music -------------------------------------------------------------------
# [stage][section][character] {track, volume}
MUSIC_TABLE = 0x800F1A0C
# Each place that has a theme: the (stage, section) pairs that play it.
MUSIC_PLACES: dict[str, tuple[tuple[int, int], ...]] = {
    names.INTRO: ((0, 0), (0, 1)),
    names.SPIDER: ((1, 0), (1, 1)),
    names.WALRUS: ((2, 0),),
    f"{names.WALRUS} (second half)": ((2, 1),),
    names.MUSHROOM: ((3, 0), (3, 1)),
    names.DRAGOON: ((4, 0), (4, 1)),
    names.STINGRAY: ((5, 0), (5, 1)),
    names.PEACOCK: ((6, 0), (6, 1)),
    names.OWL: ((7, 0), (7, 1)),
    names.BEAST: ((8, 0), (8, 1)),
    names.SPACE_PORT: ((10, 0), (10, 1)),
    names.FINAL_WEAPON_1: ((11, 0), (11, 1)),
    names.FINAL_WEAPON_2: ((12, 0), (12, 1)),
}
# Thirteen places and thirteen themes: X and Zero have an intro theme each.
THEMES: dict[str, tuple[int, int]] = {
    "Intro (X)": (16, 117), "Intro (Zero)": (19, 112), names.SPIDER: (3, 127),
    names.WALRUS: (14, 127), f"{names.WALRUS} (second half)": (9, 127), names.MUSHROOM: (6, 117),
    names.DRAGOON: (17, 120), names.STINGRAY: (18, 117), names.PEACOCK: (10, 127),
    names.OWL: (12, 127), names.BEAST: (5, 127), names.SPACE_PORT: (20, 127),
    "Final Weapon": (4, 127),
}


def home_theme(place: str, character: int) -> str:
    """The theme a place has in the base game."""
    if place == names.INTRO:
        return "Intro (X)" if character == names.X else "Intro (Zero)"
    if place in (names.FINAL_WEAPON_1, names.FINAL_WEAPON_2):
        return "Final Weapon"
    return place
