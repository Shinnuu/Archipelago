from typing import NamedTuple

from BaseClasses import Item, ItemClassification

from . import names

BASE_ID = 5440000       # X5 owns 5450000, X6 5460000, MM8 5480000


class MMX4Item(Item):
    game = names.GAME


class ItemData(NamedTuple):
    code: int | None
    classification: ItemClassification


# Ids are append-only, one block per category.
item_table: dict[str, ItemData] = {
    # +0..7  weapons, in stage bit order. All progression: the final stages ask
    # for all eight, as in X5 and X6.
    **{name: ItemData(BASE_ID + i, ItemClassification.progression)
       for i, name in enumerate(names.WEAPONS)},
    # +10..14  armor, in capsule id order. The arms and legs open locations; the
    # helmet and body never do.
    **{name: ItemData(BASE_ID + 10 + i,
                      ItemClassification.useful
                      if name in (names.ARMOR_HELMET, names.ARMOR_BODY)
                      else ItemClassification.progression)
       for i, name in enumerate(names.ARMOR_PARTS)},
    names.HEART_TANK: ItemData(BASE_ID + 20, ItemClassification.useful),
    names.SUB_TANK:   ItemData(BASE_ID + 21, ItemClassification.useful),
    names.W_TANK:     ItemData(BASE_ID + 22, ItemClassification.useful),
    names.EX_TANK:    ItemData(BASE_ID + 23, ItemClassification.useful),
    names.ULTIMATE_ARMOR: ItemData(BASE_ID + 60, ItemClassification.useful),
    names.BLACK_ZERO:     ItemData(BASE_ID + 61, ItemClassification.filler),    # looks only
    **{name: ItemData(BASE_ID + 70 + i, ItemClassification.filler)
       for i, name in enumerate(names.FILLER)},
    **{name: ItemData(BASE_ID + 80 + i, ItemClassification.progression)
       for i, name in enumerate(names.ACCESS_ITEMS)},
}

item_groups = {
    "Weapons": set(names.WEAPONS),
    "Armor": set(names.ARMOR_PARTS),
    "Armor Arms": set(names.ARMOR_ARMS),
    "Secret Armors": set(names.SECRET_ARMOR.values()),
    "Tanks": {names.SUB_TANK, names.W_TANK, names.EX_TANK},
    "Stage Access": set(names.ACCESS_ITEMS),
    "Filler": set(names.FILLER),
    # So that hinting for one of Zero's techniques finds the item behind it.
    **{technique: {weapon} for weapon, technique in names.ZERO_TECHNIQUE.items()},
}


def pool_for(character: int, locked_stages: list[str], secret_armor: bool = False) -> list[str]:
    """Every item the seed must place, before filler."""
    pool = list(names.WEAPONS)
    if character == names.X:
        pool += names.ARMOR_PARTS       # Zero cannot wear them
    pool += [names.HEART_TANK] * 8 + [names.SUB_TANK] * 2 + [names.W_TANK, names.EX_TANK]
    pool += [names.access_item(stage) for stage in locked_stages]
    if secret_armor:
        pool.append(names.SECRET_ARMOR[character])
    return pool
