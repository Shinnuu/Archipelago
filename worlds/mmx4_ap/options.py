from dataclasses import dataclass

from Options import Choice, DeathLink, DefaultOnToggle, PerGameCommonOptions, Toggle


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
    location: 36 as X, 37 as Zero, the final stages included. Energy dropped by
    enemies is unaffected.

    On these seeds a freestanding pickup restores nothing when touched the first
    time; it sends its check. Once that check is recorded it goes back to being
    an ordinary pickup.

    The intro stage's three are left alone, because the intro cannot be
    replayed.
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

    Normally the pause menu only offers "Exit" once that stage's boss is beaten.
    With this on it is always offered, in every stage except the intro.
    """
    display_name = "Exit Stage Anytime"


@dataclass
class MMX4Options(PerGameCommonOptions):
    character: Character
    pickupsanity: PickupSanity
    rematch_checks: RematchChecks
    stage_unlocks: StageUnlocks
    exit_stage_anytime: ExitStageAnytime
    death_link: DeathLink
