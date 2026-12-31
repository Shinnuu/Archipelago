from dataclasses import dataclass
from typing import Any

from Options import (Choice, DeathLink, DefaultOnToggle, OptionGroup, PerGameCommonOptions, Range,
                     StartInventoryPool, Toggle)

from . import palettes


class Character(Choice):
    """Who you play as: X or Zero.

    The seed is built for one of them - his items, his routes and his bosses -
    so start your save file as that character. The client checks the save and
    does nothing until it matches, so picking the wrong one by accident cannot
    send a check.
    """
    display_name = "Character"
    option_x = 0
    option_zero = 1
    default = 0


class PickupSanity(Toggle):
    """Freestanding pickups become checks.

    Every loose Life Energy, Weapon Energy and 1-UP placed in a stage becomes a
    location: 39 as X, 40 as Zero, the final stages included. Energy dropped by
    enemies is unaffected.

    On these seeds a freestanding pickup restores nothing when touched the first
    time; it sends its check. Once that check is recorded it goes back to being
    an ordinary pickup.

    The intro stage cannot be replayed, so clearing it sends any of its three
    you missed.
    """
    display_name = "Pickupsanity"


class RematchChecks(Toggle):
    """The eight Maverick rematches in Final Weapon 2 send checks.

    A killed rematch stays dead until you leave the stage or get a game over.
    A check you already have is never lost.
    """
    display_name = "Rematch Checks"


class StageUnlocks(Toggle):
    """Lock the eight Maverick stages behind items.

    Normally all eight are open once the intro ends. With this on exactly ONE of
    them is open at the start, decided by the seed, and each of the others needs
    its own "<Boss> Access Codes" item.

    A locked stage's portrait is greyed out on the stage select, and confirming
    it only makes a sound. Portraits of beaten Mavericks are no longer greyed on
    these seeds, so grey means locked. Codes that arrive while you are looking at
    the stage select open the stage at once, but its portrait keeps its old
    colour until the screen is next loaded.

    This adds seven items. As X the base game has too few locations to hold them,
    so Rematch Checks is switched on automatically if both it and Pickupsanity
    are off.
    """
    display_name = "Stage Unlocks"


class ExitStageAnytime(DefaultOnToggle):
    """Let you quit out of a stage you have not cleared yet.

    Normally the pause menu only offers "Escape" once that stage's boss is beaten.
    With this on it is always offered, in every stage except the intro.
    """
    display_name = "Exit Stage Anytime"


class SecretArmorsInPool(Toggle):
    """Add your character's secret armor to the item pool.

    X gets the Ultimate Armor: every armor part at once, the Plasma Shot, and
    Nova Strikes that cost nothing. He changes into it the next time a stage
    loads. Zero gets Black Zero, which in this game is only a new coat of paint.

    In the base game both are button codes at the character select. Those still
    work; this only decides whether the armor is also an item. It is never
    needed to finish.
    """
    display_name = "Secret Armors In Pool"


class TextSkip(DefaultOnToggle):
    """Make dialogue get out of the way.

    Every text box appears complete and moves on by itself, so briefings, boss
    introductions and in-stage talk play through without a button press. Nothing
    that decides anything is answered for you.

    You will not be able to follow the story at this speed. Turn it off for a
    first playthrough.
    """
    display_name = "Text Skip"


class SkipIntroVideos(DefaultOnToggle):
    """Go to the title screen without the opening movie, and stay there.

    Also stops the title screen from starting its demos when left alone. The
    Capcom logo still plays, and so do the videos that belong to the story, which
    you can skip with Start.
    """
    display_name = "Skip Intro Videos"


class StartingHp(Range):
    """How much life you start with. Vanilla is 32.

    1 is one hit from anything. The most is 126, one short of what the game can
    count to. Heart Tanks still add on top (see Life Per Heart Tank).

    The life bar has room for 48. With a higher maximum it is drawn full at your
    maximum and empties in proportion, so each point of life is a smaller step.
    """
    display_name = "Starting Life"
    range_start = 1
    range_end = 126
    default = 32


class HeartTankValue(Range):
    """How much life each Heart Tank adds. Vanilla is 2.

    There are eight, so 2 takes a normal run from 32 to 48. 0 makes them worth
    nothing: the checks still send, your life does not grow. The total stops at
    126.
    """
    display_name = "Life Per Heart Tank"
    range_start = 0
    range_end = 64
    default = 2


class BossHPRandomization(Choice):
    """Randomize how much health bosses have.

    Each boss rolls once, and a Maverick's rematch uses the same roll.

    off: every boss has 48
    weak: 40-80% of normal
    regular: 70-130% of normal
    strong: 120-200% of normal
    chaotic: 25-250% of normal

    Covers the eight Mavericks, Colonel, Double, General and Sigma's first two
    forms. The intro boss, Iris and Sigma's last form keep their health.

    The bar always starts full, whatever the roll, so watch how fast it drops.
    Bosses change their behaviour at fixed amounts of health, so a boss with
    little of it can start in its angrier phase.
    """
    display_name = "Boss HP Randomization"
    option_off = 0
    option_weak = 1
    option_regular = 2
    option_strong = 3
    option_chaotic = 4
    default = 0


class BossDamage(Choice):
    """Randomize how much damage bosses do to you.

    Each boss rolls once and everything it throws at you scales together, so its
    light attacks stay light next to its heavy ones.

    off: unchanged
    weak: 50-90% of normal
    regular: 80-130% of normal
    strong: 120-200% of normal
    chaotic: 25-250% of normal

    Applies from the moment a boss's life bar is on screen. Instant kills stay
    instant kills, and nothing rolls to zero. The intro boss is left alone.
    """
    display_name = "Boss Damage"
    option_off = 0
    option_weak = 1
    option_regular = 2
    option_strong = 3
    option_chaotic = 4
    default = 0


class WeaponDamage(Choice):
    """Randomize how much damage YOUR weapons do.

    Each weapon is rolled once for the whole seed, charged and plain together, so
    part of a run is finding out which one turned out to be good.

    off: unchanged
    weak: 50-90% of normal
    regular: 80-130% of normal
    strong: 120-200% of normal
    chaotic: 25-250% of normal

    Weaknesses are kept: a weapon scales by the same amount against everything.
    Nothing rolls to zero, and what a weapon could not hurt before it still
    cannot. Walls and gates are not affected.

    Most hits on a boss are only 1 to 5 points, so small changes round away.
    """
    display_name = "Weapon Damage"
    option_off = 0
    option_weak = 1
    option_regular = 2
    option_strong = 3
    option_chaotic = 4
    default = 0


class BossWeaknesses(Toggle):
    """Shuffle which weapon each Maverick is weak to.

    Every Maverick keeps the same set of strengths and weaknesses, but dealt out
    to different weapons: the one that used to do the most may now bounce off.
    The X-Buster and the Z-Saber are never affected, so every Maverick can still
    be beaten with what you start with.

    Only the damage moves. A boss still flinches in its special way at the weapon
    it always did, as long as that weapon still hurts it. Sigma and the other bosses of the final stages are left alone.

    Mega Man X5 and X6 do not have this option.
    """
    display_name = "Shuffle Boss Weaknesses"


class StageMusic(Toggle):
    """Shuffle the music between stages.

    The thirteen stage themes, X's and Zero's intro music included, are dealt out
    again among the thirteen places that play one. No stage keeps its own, and
    Final Weapon 1 and 2, which normally share a theme, get one each.

    Boss music, menus and the ending are not changed. Purely cosmetic.
    """
    display_name = "Stage Music"


def _palette_option(class_name: str, display_name: str, subject: str, extra: str) -> Any:
    """Vanilla plus every preset, generated so the two lists cannot drift apart."""
    return type(class_name, (Choice,), {
        "__doc__": f"""Recolour {subject}.

    Cosmetic only, and faces and skin are never repainted.{extra}

    You do not need a new seed to change your mind: name a colour under
    `mmx4_ap_options` in your host.yaml and open the patch again. A colour named
    there wins over this one.
    """,
        "__module__": __name__,
        "display_name": display_name,
        "default": 0,
        **{f"option_{key}": value for value, key in enumerate(palettes.OPTION_KEYS)},
    })


XPalette = _palette_option(
    "XPalette", "X Colour", "X and his armor",
    " The colours X takes on\n    with a special weapon selected stay the weapon's own. Does nothing on a Zero\n    seed.")
ZeroPalette = _palette_option(
    "ZeroPalette", "Zero Colour", "Zero",
    " Zero keeps his blond\n    hair. Black Zero keeps his own colours. Does nothing on an X seed.")
UltimatePalette = _palette_option(
    "UltimatePalette", "Ultimate Armor Colour", "the Ultimate Armor",
    " Does nothing on a\n    Zero seed, or if you never wear it.")


class RandomizeOptions(Toggle):
    """Let the seed pick your gameplay options for you.

    Rolls Stage Unlocks, Secret Armors In Pool, Boss HP Randomization, Boss
    Damage, Weapon Damage and Shuffle Boss Weaknesses, replacing whatever you set
    for them. Your character, the options that only add checks, your starting
    life and the conveniences stay as you chose them.
    """
    display_name = "Randomize Options"


RANDOMIZED_OPTIONS = ("stage_unlocks", "secret_armors_in_pool", "boss_hp_randomization", "boss_damage",
                      "weapon_damage", "boss_weaknesses")


@dataclass
class MMX4Options(PerGameCommonOptions):
    start_inventory_from_pool: StartInventoryPool
    character: Character
    pickupsanity: PickupSanity
    rematch_checks: RematchChecks
    stage_unlocks: StageUnlocks
    secret_armors_in_pool: SecretArmorsInPool
    exit_stage_anytime: ExitStageAnytime
    text_skip: TextSkip
    skip_intro_videos: SkipIntroVideos
    starting_hp: StartingHp
    heart_tank_value: HeartTankValue
    boss_hp_randomization: BossHPRandomization
    boss_damage: BossDamage
    weapon_damage: WeaponDamage
    boss_weaknesses: BossWeaknesses
    stage_music: StageMusic
    x_palette: XPalette
    zero_palette: ZeroPalette
    ultimate_palette: UltimatePalette
    randomize_options: RandomizeOptions
    death_link: DeathLink


OPTION_GROUPS = [
    OptionGroup("Checks and Items", [PickupSanity, RematchChecks, StageUnlocks, SecretArmorsInPool]),
    OptionGroup("Convenience", [ExitStageAnytime, TextSkip, SkipIntroVideos]),
    OptionGroup("Difficulty", [StartingHp, HeartTankValue, BossHPRandomization, BossDamage, WeaponDamage,
                               BossWeaknesses, RandomizeOptions]),
    OptionGroup("Cosmetic", [StageMusic, XPalette, ZeroPalette, UltimatePalette]),
]
