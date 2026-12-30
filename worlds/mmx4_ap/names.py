"""Names and game ids for Mega Man X4 (PS1, NTSC-U, SLUS-00561).

STAGES is in the game's own stage id order (1-8), and that order is the bit
order of the kill record, the weapon list and the Heart Tank record. Never
reorder it.
"""

GAME = "MMX4"

X, ZERO = 0, 1                      # the game's own character byte
CHARACTER_NAME = {X: "X", ZERO: "Zero"}

# ---- Stages ------------------------------------------------------------------
SPIDER = "Web Spider"
WALRUS = "Frost Walrus"
MUSHROOM = "Split Mushroom"
DRAGOON = "Magma Dragoon"
STINGRAY = "Jet Stingray"
PEACOCK = "Cyber Peacock"
OWL = "Storm Owl"
BEAST = "Slash Beast"
STAGES = [SPIDER, WALRUS, MUSHROOM, DRAGOON, STINGRAY, PEACOCK, OWL, BEAST]
STAGE_BIT = {stage: 1 << i for i, stage in enumerate(STAGES)}

INTRO = "Intro Stage"
MEMORIAL_HALL = "Memorial Hall"
SPACE_PORT = "Space Port"
FINAL_WEAPON_1 = "Final Weapon 1"
FINAL_WEAPON_2 = "Final Weapon 2"
STAGE_NAME = {0: INTRO, **{i + 1: s for i, s in enumerate(STAGES)},
              9: MEMORIAL_HALL, 0xA: SPACE_PORT, 0xB: FINAL_WEAPON_1, 0xC: FINAL_WEAPON_2}

# ---- Items -------------------------------------------------------------------
LIGHTNING_WEB = "Lightning Web"
FROST_TOWER = "Frost Tower"
SOUL_BODY = "Soul Body"
RISING_FIRE = "Rising Fire"
GROUND_HUNTER = "Ground Hunter"
AIMING_LASER = "Aiming Laser"
DOUBLE_CYCLONE = "Double Cyclone"
TWIN_SLASHER = "Twin Slasher"
WEAPONS = [LIGHTNING_WEB, FROST_TOWER, SOUL_BODY, RISING_FIRE,
           GROUND_HUNTER, AIMING_LASER, DOUBLE_CYCLONE, TWIN_SLASHER]
BOSS_WEAPON = dict(zip(STAGES, WEAPONS))
WEAPON_BIT = {weapon: 1 << i for i, weapon in enumerate(WEAPONS)}

# The same eight bits give Zero these techniques. Item names stay the same for
# both characters; these are aliases for hints and for the client's messages.
ZERO_TECHNIQUE = {
    LIGHTNING_WEB: "Raijingeki",
    FROST_TOWER: "Hyouretsuzan",
    SOUL_BODY: "Kuuenbu",           # double jump and spin slash
    RISING_FIRE: "Ryuenjin",
    GROUND_HUNTER: "Hisuishou",     # air dash
    AIMING_LASER: "Rakuhouha",
    DOUBLE_CYCLONE: "Tenkuuha",
    TWIN_SLASHER: "Shippuuga",
}

ARMOR_HELMET = "Armor Helmet"
ARMOR_BODY = "Armor Body"
ARMOR_STOCK = "Armor Arms (Stock Charge)"
ARMOR_PLASMA = "Armor Arms (Plasma Shot)"
ARMOR_LEGS = "Armor Legs"
ARMOR_ARMS = [ARMOR_STOCK, ARMOR_PLASMA]
# In the order of the game's capsule ids, which is also AP_CAPSULE's index.
ARMOR_PARTS = [ARMOR_HELMET, ARMOR_BODY, ARMOR_STOCK, ARMOR_PLASMA, ARMOR_LEGS]
ARMOR_BIT = {ARMOR_HELMET: 1, ARMOR_BODY: 2, ARMOR_STOCK: 4, ARMOR_PLASMA: 4,
             ARMOR_LEGS: 8}
ARM_TYPE = {ARMOR_STOCK: 1, ARMOR_PLASMA: 2}

ULTIMATE_ARMOR = "Ultimate Armor"
BLACK_ZERO = "Black Zero"
SECRET_ARMOR = {X: ULTIMATE_ARMOR, ZERO: BLACK_ZERO}

HEART_TANK = "Heart Tank"
SUB_TANK = "Sub Tank"
W_TANK = "W Tank"
EX_TANK = "EX Tank"

SMALL_LIFE_ENERGY = "Small Life Energy"
LARGE_LIFE_ENERGY = "Large Life Energy"
SMALL_WEAPON_ENERGY = "Small Weapon Energy"
LARGE_WEAPON_ENERGY = "Large Weapon Energy"
EXTRA_LIFE = "Extra Life"
FILLER_WEIGHTS = [
    (SMALL_LIFE_ENERGY, 10),
    (LARGE_LIFE_ENERGY, 5),
    (SMALL_WEAPON_ENERGY, 8),
    (LARGE_WEAPON_ENERGY, 4),
    (EXTRA_LIFE, 3),
]
FILLER = [name for name, _weight in FILLER_WEIGHTS]


def access_item(stage: str) -> str:
    return f"{stage} Access Codes"


ACCESS_ITEMS = [access_item(stage) for stage in STAGES]

# ---- Locations ---------------------------------------------------------------
INTRO_CLEAR = f"{INTRO} - Clear"
VICTORY = "Sigma Defeated"

COLONEL_1 = f"{MEMORIAL_HALL} - Colonel Defeated"       # X only
COLONEL_2 = f"{SPACE_PORT} - Colonel Defeated"
DOUBLE = f"{FINAL_WEAPON_1} - Double Defeated"          # X only
IRIS = f"{FINAL_WEAPON_1} - Iris Defeated"              # Zero only
GENERAL = f"{FINAL_WEAPON_1} - General Defeated"
ENDGAME_LOCATIONS = [COLONEL_1, COLONEL_2, DOUBLE, IRIS, GENERAL]


def boss_location(stage: str) -> str:
    return f"{stage} - Boss Defeated"


def heart_location(stage: str) -> str:
    return f"{stage} - Heart Tank"


def rematch_location(stage: str) -> str:
    return f"{stage} - Rematch"


# (stage, tank, bit in the upgrades word and in the tank record)
TANKS = [
    (WALRUS, W_TANK, 0x4000),
    (WALRUS, EX_TANK, 0x8000),
    (STINGRAY, SUB_TANK, 0x2000),
    (PEACOCK, SUB_TANK, 0x1000),
]


def tank_location(stage: str, tank: str) -> str:
    return f"{stage} - {tank}"


# In capsule id order, like ARMOR_PARTS.
CAPSULE_HELMET = f"{PEACOCK} - Armor Capsule"
CAPSULE_BODY = f"{DRAGOON} - Armor Capsule"
CAPSULE_STOCK = f"{OWL} - Armor Capsule (Stock Charge)"
CAPSULE_PLASMA = f"{OWL} - Armor Capsule (Plasma Shot)"
CAPSULE_LEGS = f"{SPIDER} - Armor Capsule"
CAPSULES = [CAPSULE_HELMET, CAPSULE_BODY, CAPSULE_STOCK, CAPSULE_PLASMA, CAPSULE_LEGS]
CAPSULE_STAGE = [PEACOCK, DRAGOON, OWL, OWL, SPIDER]

# Final Weapon 2's teleporters, as flag index - 8 = checkpoint - 2. Read from the
# disc: each checkpoint starts the player in the room where that boss is placed.
REMATCH_ORDER = [DRAGOON, PEACOCK, MUSHROOM, STINGRAY, OWL, SPIDER, BEAST, WALRUS]
