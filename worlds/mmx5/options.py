from dataclasses import dataclass

from Options import (Choice, DeathLink, DefaultOnToggle, PerGameCommonOptions,
                     Range, StartInventoryPool, Toggle)

from . import palettes


# ---- Player colours ---------------------------------------------------------
# Cosmetic recolouring of the player sprites. Chosen here like every other
# option and baked into the .apmmx5 when the seed is generated, so they appear
# on the website generator, are validated at generation rather than failing
# quietly at patch time, and land in the spoiler.
#
# They began as host.yaml-only settings, and player feedback was consistently
# "why do I have to edit a file I have never opened". host.yaml still works,
# but only as an OVERRIDE - see MMX5Settings and palettes.overrides() for why
# `vanilla` there cannot mean "force vanilla".
_PALETTE_DOC = """Recolour {subject}.

    Cosmetic only - no logic, items or locations change, and two players in the
    same multiworld can pick differently.

    `vanilla` leaves it alone. `random` works as it does on any Archipelago
    option: it is rolled when the seed is generated, so your colour is fixed
    and appears in the spoiler rather than shifting under you. It picks from
    the whole list, so it can land on vanilla.

    Every repainted entry keeps its original brightness and takes only the
    preset's hue and saturation, so shading and outlines survive. Faces and
    skin are never repainted.{extra}

    You do not need a new seed to change your mind: name a colour under
    `mmx5_options` in your own host.yaml and re-patch. Anything named there
    wins over this setting.
    """


def _palette_option(class_name: str, display_name: str, subject: str,
                    extra: str = ""):
    """Build one 19-value Choice: vanilla plus the eighteen presets.

    Generated rather than hand-written so the option can never offer a preset
    palettes.py does not have, or miss one it does.
    """
    namespace = {
        "__doc__": _PALETTE_DOC.format(subject=subject, extra=extra),
        "__module__": __name__,
        "display_name": display_name,
        "default": 0,
    }
    for value, key in enumerate(palettes.OPTION_KEYS):
        namespace["option_" + key] = value
    return type(class_name, (Choice,), namespace)


XPalette = _palette_option(
    "XPalette", "X Colour", "X's own armour",
    "\n\n    The Fourth Armor has no setting of its own: it is drawn from X's"
    "\n    palette, so this recolours it too.")
ZeroPalette = _palette_option(
    "ZeroPalette", "Zero Colour", "Zero",
    "\n\n    Zero keeps his blond hair and his helmet crystal.")
FalconPalette = _palette_option(
    "FalconPalette", "Falcon Armor Colour", "the Falcon Armor")
GaeaPalette = _palette_option(
    "GaeaPalette", "Gaea Armor Colour", "the Gaea Armor")
UltimatePalette = _palette_option(
    "UltimatePalette", "Ultimate Armor Colour", "the Ultimate Armor")


class Goal(Choice):
    """Victory condition.

    all_mavericks: defeat all 8 Mavericks, then reach and defeat Sigma. The
    default, and the way most people want to play.

    sigma: defeat Sigma, however you got there. Mega Man X5 opens the endgame
    when the Eurasia colony situation resolves, and that can happen with only 6
    Mavericks down - so under this goal a run can legitimately finish without
    fighting all eight.

    launch: collect all 8 Enigma/Shuttle Parts, then launch. Neither launcher
    can fire until every part is in hand: the game no longer launches by itself,
    and choosing "yes" early just closes the prompt. Zero Space stays shut until
    you launch. This changes the disc, so patch from this seed's own file.

    mavericks_launch_sigma: all of it, in order. Defeat all 8 Mavericks and
    collect all 8 Enigma/Shuttle Parts, launch, then reach and defeat Sigma.
    Launches are locked the same way until both are done, and the seed ends at
    Sigma rather than at the launch. This changes the disc too.
    """
    display_name = "Goal"
    option_sigma = 0
    option_launch = 1
    option_all_mavericks = 2
    option_mavericks_launch_sigma = 3
    default = 2

    @property
    def locks_launches(self) -> bool:
        """Goals that hold both launches until every part is in hand. The disc
        lock, the parts' classification and the endgame's logic all key on this
        one answer; client.LAUNCH_LOCK_GOALS is its copy on the client side."""
        return self.value in (self.option_launch,
                              self.option_mavericks_launch_sigma)


class BossDifficulty(Choice):
    """How hard bosses start out.

    Mega Man X5 scales bosses with a "Boss Level" derived from how many hours
    remain on the colony countdown. The randomizer freezes that countdown, so
    this option chooses what it freezes at - which fixes where the difficulty
    curve begins.

    relaxed: 17 hours remaining, starting Boss Level 1. The gentlest bosses.
    standard: 8 hours remaining, starting Boss Level 9. The default.
    intense: 1 hour remaining, starting Boss Level 17. The hardest bosses.

    Note that FEWER hours means a HIGHER level - the game ramps up as the
    crisis deepens, so "intense" is the one-hour setting.

    Boss Level scales boss HP, not their attack patterns, so higher settings
    make fights longer rather than smarter. It also decides the reward a boss
    gives in the original game: level 4+ offers the Life Up / Energy Up
    choice, and level 8+ upgrades that and adds an equippable Part. On
    "standard" you are past both thresholds from the very first fight; on
    "relaxed" they arrive partway through the run.

    Whatever you pick, the level still climbs as you play - +1 for each
    Maverick defeated and each special weapon you own, recalculated when you
    enter a stage. This only sets the starting point.

    This can never make a seed unbeatable: Archipelago's checks do not depend
    on Boss Level. The DNA reward locations are checked when the boss dies
    rather than when the reward appears, precisely so a low setting cannot
    make them unobtainable.
    """
    # Implementation: the client pins the countdown in frames (relaxed 17 h,
    # standard 8 h, intense 1 h); hours-remaining -> base follows the formula
    # in the research notes, mmx5-ram-notes.md. The base stays fixed all run
    # while the Maverick and weapon terms still climb. "standard" reproduces
    # the 8-hour pin the world used before this became an option.
    display_name = "Boss Difficulty"
    option_relaxed = 0
    option_standard = 1
    option_intense = 2
    default = 1


class LaunchOdds(Choice):
    """Whether a launch is a sure thing or a gamble.

    deterministic: a launch succeeds exactly when you hold all 4 of that
    launcher's parts, and fails otherwise. No dice. The default, and the one to
    use with any goal unless you want the gamble. Under the `launch` and
    `mavericks_launch_sigma` goals you need all 8 before either will fire.

    vanilla: restores the original game's gamble - more parts means better
    odds, but never certainty. Mega Man X5 rolls against a score derived from
    the parts you hold:

      Enigma   - no parts 6.25%, any parts 12.5% (extra Enigma parts add
                 nothing in the original game either)
      Shuttle  - no parts 12.5%, 1-2 parts 37.5%, 3-4 parts 75%

    WARNING - under the `launch` goal this can make a seed unwinnable. That
    goal needs a SUCCESSFUL launch, you only get two attempts (the Enigma,
    then the Shuttle), and even with all 8 parts, which you need before either
    will fire, they are 12.5% and 75%. Fail both and the colony falls with no
    third chance. This combination is allowed on purpose, but it is a real
    gamble with your whole run, not a difficulty slider.

    `mavericks_launch_sigma` cannot be lost this way: once you can launch, even
    a failed Shuttle opens Zero Space.

    Under the `all_mavericks` goal no launch can succeed before all 8 Mavericks
    are down, whatever this is set to - otherwise an early success would open
    the endgame ahead of the goal.
    """
    display_name = "Launch Odds"
    option_deterministic = 0
    option_vanilla = 1
    default = 0


class TextSkip(Toggle):
    """Make dialogue get out of the way.

    Mega Man X5 types dialogue out one character every 5 frames and then waits
    for a button on every box. A single line can run past 200 characters, which
    is about 20 seconds of typing before you can even press advance.

    With this on, each box appears instantly and advances by itself, so
    cutscenes and Alia's in-stage calls play through without input.

    Choices are NOT skipped. Alia's Life Up / Energy Up reward prompt still
    stops and waits for you to pick, and the Enigma / Shuttle launch decision
    is a stage-select menu that this does not touch at all. Nothing that
    affects your run gets answered for you.

    You will not be able to read the story at this speed. Leave it off for a
    first playthrough.
    """
    display_name = "Text Skip"


class SecretArmorsInPool(Toggle):
    """Add Ultimate Armor and Black Zero to the item pool.

    In the base game both come from a single hidden capsule in Zero Space, so
    you only ever see them right at the end. With this on they are shuffled
    into the multiworld and can turn up at any point in the run.

    Ultimate Armor is X's (unlimited Giga Attack, air dash in any direction);
    Black Zero is Zero's (stronger, faster, and his Z-Saber techniques cost no
    weapon energy). Each only does anything for its own character, so on a
    seed where you stick to one of them the other is dead weight - they are
    never required for anything.

    The Zero Space capsule still works normally, so you can also just find
    them the vanilla way. Receiving an armor first makes that capsule vanish,
    since the game hides a capsule whose armor you already have.

    The two arrive on different schedules: Ultimate Armor shows up at your next
    stage entry, not in the stage you are standing in when it arrives, because
    the game decides which armor X wears as the stage loads. Black Zero applies
    on the spot.
    """
    display_name = "Secret Armors In Pool"


class BossHPRandomization(Choice):
    """Randomize how much HP bosses have.

    Mavericks in their own stages, mid-bosses, Dynamo and the Zero duel are
    affected. The roll SCALES what the game would normally give, so Boss
    Level still matters: a tough setting on `intense` boss difficulty
    compounds.

    The Zero Space stage - the Boss Rush rematches and Sigma - is deliberately
    left alone. The rematch bosses do not take their HP from the byte this
    option changes (they read 127 there while fighting with 58 HP), so
    randomizing it would not change those fights, it would only make their
    health bars disagree with their actual health. Sigma shares that stage and
    so keeps his normal HP too.

    off: bosses keep their normal HP
    weak: 40-80% of normal
    regular: 70-130% of normal
    strong: 120-200% of normal
    chaotic: 25-250% of normal

    Each stage rolls once per visit, and the roll is fixed for a given seed
    and situation - dying and retrying gives you the same fight. Bosses met
    during the same visit to a stage (a mid-boss and the stage boss) share
    that stage's roll.

    HP is capped at 127 by the game, so very high rolls on a late-game boss
    can hit that ceiling and come out lower than the multiplier suggests.
    There is a floor at 32 for the same reason in reverse: the game draws the
    boss health bar from a set of pre-rendered pieces that only go down to 32
    HP, and below that the bar renders as garbage. The floor never raises a
    boss above the HP it would have had normally, so `weak` stays weak.

    A boss with less HP can also start below its own phase-change threshold,
    so a low roll may put a boss straight into its more aggressive behaviour.
    """
    display_name = "Boss HP Randomization"
    option_off = 0
    option_weak = 1
    option_regular = 2
    option_strong = 3
    option_chaotic = 4
    default = 0


class PickupSanity(Toggle):
    """Freestanding pickups become checks.

    Every loose Life Energy, Weapon Energy and 1-UP capsule sitting in a stage
    becomes an Archipelago location - 32 in total, including the ones in Zero
    Space and Sigma's stage. Energy dropped by defeated enemies is unaffected.

    On these seeds a freestanding capsule no longer restores anything when
    touched: collecting it sends its check instead, and the energy it held is
    in the item pool as filler. A capsule keeps respawning until its check is
    confirmed, so nothing is lost to a drop or disconnect.

    The intro stage's single capsule is deliberately NOT a location - the
    intro cannot be revisited, which would make it permanently missable.
    """
    display_name = "Pickupsanity"


class StageUnlocks(Toggle):
    """Lock the eight Maverick stages behind items.

    Normally all eight are open from the moment the intro ends. With this on
    exactly ONE of them is open at the start - which one is decided by the seed
    - and each of the others needs its own "<Boss> Access Codes" item, shuffled
    into the multiworld like anything else.

    A locked stage still shows on the stage-select screen and the cursor still
    moves onto it; pressing confirm simply does nothing until you hold its
    codes. Nothing else about the screen changes - the countdown, the
    Enigma/Shuttle/Zero Space entry and the endgame all behave exactly as they
    normally would.

    Client-side, so it needs no disc change and works on a disc you have
    already patched.
    """
    display_name = "Stage Unlocks"


class ExitStageAnytime(DefaultOnToggle):
    """Let you quit out of a stage you have not cleared yet.

    Normally the pause menu only offers "Exit Stage" once you have already
    beaten that stage's boss, which is exactly backwards here: a randomized
    run is full of trips into a stage for one check you can now reach, and of
    entries into a stage you cannot finish yet. Without this, leaving means
    dying repeatedly or clearing a stage you did not come for.

    Since 0.6.2 this covers every stage - the Maverick eight, the Enigma and
    Shuttle sorties, Sigma's stage and Zero Space. Only the intro stays
    excluded, because leaving it early strands your story progress and there
    is no stage select to return to yet.

    Escaping Zero Space is safe: it does not count as having passed the
    stage, so the stage and the check inside it are still there to come back
    to. Confirmed live in Zero Space 1.

    Changes the disc.
    """
    display_name = "Exit Stage Anytime"


class WaterStageSpeed(Choice):
    """Speed up Duff McWhalen's forced-scrolling water section.

    The chase scrolls at a fixed pace you cannot outrun, which is a long wait
    every time you re-enter the stage for a check. This multiplies the scroll
    speed; the stage still plays the same, it just stops taking as long.

    off: unchanged
    fast: 1.25x
    faster: 1.5x
    fastest: about 1.9x

    Changes the disc.
    """
    display_name = "Water Stage Speed"
    option_off = 0
    option_fast = 1
    option_faster = 2
    option_fastest = 3
    default = 0


class WeaponDamage(Choice):
    """Randomize how much damage YOUR weapons do.

    Every one of X's and Zero's attacks is rolled separately and then stays
    that way for the whole seed - so a run is partly about finding out which
    of your weapons turned out to be the good one.

    off: unchanged
    weak: 50-90% of normal
    regular: 80-130% of normal
    strong: 120-200% of normal
    chaotic: 25-250% of normal

    Each weapon rolls on its own, but a weapon rolls ONCE: its charged shot
    scales by the same amount as its uncharged one, so a charged shot can
    never come out weaker than the plain shot. The same goes for X's buster
    across all its charge levels.

    Nothing can roll to zero: the game already refuses to deal less than 1
    damage. Attacks that deal no damage in the first place, and the handful
    that are instant kills, are left exactly as they are.

    Worth knowing if you also turn on Boss HP Randomization - the two stack,
    and `weak` weapons against `strong` bosses is a long afternoon.

    Changes the disc.
    """
    display_name = "Weapon Damage"
    option_off = 0
    option_weak = 1
    option_regular = 2
    option_strong = 3
    option_chaotic = 4
    default = 0


class BossDamage(Choice):
    """Randomize how much damage the eight Mavericks do to YOU.

    The mirror of Weapon Damage. Each of the eight rolls once and keeps the
    shape of its own move set, so a boss's light pokes stay light next to its
    big attack - the whole fight gets more or less dangerous together.

    off: unchanged
    weak: 50-90% of normal
    regular: 80-130% of normal
    strong: 120-200% of normal
    chaotic: 25-250% of normal

    This covers the Mavericks' own attacks. Attacks they share with ordinary
    enemies are left alone, and so are the handful of instant kills - a crush
    or a pit is still a crush or a pit.

    Nothing rolls to zero. Note this is separate from Boss HP Randomization:
    that one changes how long a boss lasts, this one changes how badly it
    hurts. Turning on `strong` for both is a considerably harder game.

    Changes the disc.
    """
    display_name = "Boss Damage"
    option_off = 0
    option_weak = 1
    option_regular = 2
    option_strong = 3
    option_chaotic = 4
    default = 0


class StageMusic(Toggle):
    """Shuffle the music between stages.

    Every stage keeps a real stage theme - the thirteen themes the stages
    already use are dealt back out among them. Grizzly Slash might get
    Mattrex's music, Zero Space might get a Maverick's, and no stage keeps the
    theme it started with.

    There are seventeen places and thirteen themes, so four themes turn up in
    two places. Every theme is still used somewhere.

    Places that share music in the base game are split: Zero Space 1, Zero
    Space 2 and the X-vs-Zero duel each get their own theme, as do the Enigma
    and shuttle sorties.

    ONLY stages change. The hub, the stage select, cutscenes, the results and
    transition screens, every jingle and the ending keep their vanilla music.

    A stage sounds the same every time you enter it.

    Purely cosmetic - it moves no checks and changes no logic.

    Changes the disc.
    """
    display_name = "Stage Music"


class StartingHp(Range):
    """How much life X and Zero start with. Vanilla is 32.

    1 is one hit from anything. 127 is the most the game can hold - it reads
    the maximum with a SIGNED byte load, so 128 and above would read as
    negative - and this stops there. All of it plays.

    ABOVE 64 the life bar runs past the end of its own frame. The frame has
    seventeen sizes covering 32 to 64 and stops growing there, while the fill
    keeps going one notch per point, so a very large maximum draws a bar that
    overflows its container. That is how most games in this genre draw a bar
    past their vanilla maximum, and it is accepted here rather than treated as
    a fault. The extra life is real.

    BELOW 32 the bar would draw other HUD sprites, because its frame index runs
    off the front of the artwork. That is fixed on the disc: the frame stops
    shrinking at its smallest real size, so a low-life run looks right from the
    first frame. The edit is applied only to seeds that start below 32; every
    other seed's disc is byte-identical.

    Heart Tanks add on top (see `heart_tank_value`), as do the Life Up rewards
    Alia offers after a boss, and the total is capped at 127.

    THE LAST 16 POINTS ARE HELD BACK until you have earned them. Alia's
    eight Life Up rewards are worth 2 each, and the game hands them out
    without checking the ceiling - a run already sitting at 127 when one
    lands would push the maximum past what the game can read, which breaks
    the life bar and freezes the player. So the client stops 2 short for
    every Life Up you have not collected yet, and gives each one back as it
    arrives. A 127 start therefore shows 111 on a new save and reaches 127
    once all eight rewards are in. Nothing is lost - only deferred.

    APPLIED TO A NEW SAVE, once, when the client first adopts it. A save that
    is already part of this seed is left alone, so changing this mid-run does
    nothing until you start a new game.
    """
    display_name = "Starting Life"
    range_start = 1
    range_end = 127
    default = 32


class HeartTankValue(Range):
    """How much life each Heart Tank is worth. Vanilla is 2.

    X5 has 8 Heart Tanks, which at 2 each is what takes a vanilla run from 32
    to 48 - the other 16 points come from Alia's Life Up rewards, which are not
    Archipelago items and are NOT affected by this setting. They stay worth 2
    each, and they still count on top of whatever you set here.

    0 makes Heart Tanks worth nothing - the check still sends, the gauge does
    not move.

    The total is capped at 127, the most the game can hold, so a large value
    reaches the top sooner rather than going past it - and short of that
    while Alia still owes you Life Up rewards, which the game grants without
    checking the ceiling. See `starting_hp`.

    Above 2 you will pass 64 part-way through the run, and from there the bar
    draws longer than its own frame. See `starting_hp`: that is accepted, not
    a fault.

    Heart Tanks received from the multiworld raise BOTH characters, unlike
    vanilla, where the pickup only boosts whoever collected it.

    APPLIED AS EACH HEART TANK ARRIVES, so changing this mid-run affects only
    the ones you receive afterwards - the life you already have is kept.

    Weapon energy is untouched - EX items keep their vanilla step.
    """
    display_name = "Life Per Heart Tank"
    range_start = 0
    range_end = 64
    default = 2


class RandomizeOptions(Toggle):
    """Let the seed pick your gameplay options for you.

    Rolls `goal`, `boss_difficulty`, `launch_odds`, `text_skip`,
    `pickupsanity`, `boss_hp_randomization`, `weapon_damage`,
    `boss_damage`, `secret_armors_in_pool`, `stage_unlocks` and
    `dna_parts_in_pool`.
    Whatever you wrote for those in your YAML is ignored. `endgame_checks` is left alone — it only ever adds
    checks, so there is nothing to gamble on.

    Two combinations are corrected after the roll, because they are traps
    rather than interesting outcomes:

    - `launch` goal with vanilla launch odds can produce a seed nobody can
      finish (two attempts, 75% at best), so the odds are forced back to
      deterministic if the goal lands on `launch`.
    - If the options rolled add more items than the seed has locations,
      `pickupsanity` is switched on to make room rather than failing.

    The result is written to the spoiler log, so you can see what you got.

    Note this can turn on options that change the disc (`pickupsanity`,
    `text_skip`, `launch_odds`), so patch your disc from the generated file
    rather than reusing an old one.
    """
    display_name = "Randomize Options"


class DNAPartsInPool(Choice):
    """Shuffle the equippable DNA Parts into the item pool.

    Mega Man X5 has 16 Parts, but a normal playthrough only ever yields 8 of
    them: each Maverick offers two — one for Life+, one for Energy+ — and
    Alia's prompt makes you give up the other permanently.

    off: Parts work like the base game.

    vanilla_pairs: the seed picks one Part from each boss's pair and shuffles
    those 8 into the multiworld, mirroring vanilla's 8-of-16 economy — the
    Part you end up with has nothing to do with which prompt you answered.
    (`true` in an older YAML means this.)

    all: every one of the 16 Parts enters the pool, including both halves of
    each pair — something the base game never allows. This adds 16 items
    instead of 8, so the seed needs the location budget for it: turn on
    `rematch_checks` and/or `pickupsanity` to make room.

    The Parts the game would have handed you are suppressed, so Parts arrive
    only from the multiworld. The "DNA Part" locations are unchanged and still
    check on the boss kill.

    Six Parts only do anything for one character (Burst Shots, Ultimate Buster
    and Quick Charge are X's; Z-Saber Plus, Z-Saber Extend and Shot Eraser are
    Zero's), so none of them is ever required for anything — on a run played as
    one character the other's are dead weight.

    Client-side, so it needs no disc change.
    """
    display_name = "DNA Parts In Pool"
    option_off = 0
    option_vanilla_pairs = 1
    option_all = 2
    alias_false = 0
    alias_true = 1
    default = 0


class EndgameChecks(DefaultOnToggle):
    """Clearing a Zero Space stage sends a check.

    Adds three locations — Zero Space 1, Zero Space 2 and the X vs Zero fight.
    Without this the entire endgame contains nothing to find: every check in a
    normal seed sits in the eight Maverick stages, so the last stretch of the
    run is pure travel.

    Sigma himself is not a location, because beating him is the goal.

    Client-side, so it needs no disc change.
    """
    display_name = "Endgame Checks"


class RematchChecks(Toggle):
    """Boss Rush rematch kills send checks.

    Adds eight locations, one per Maverick, for defeating their rematch in
    Zero Space's Boss Rush. Together with Endgame Checks this gives the last
    stretch of a run something to find - and it finally makes the rush pay
    for its trouble, which is the most-requested thing testers have asked for.

    Nothing is ever lost in the rush: a killed rematch's teleporter stays
    closed for the rest of that visit, but leaving the stage and re-entering
    resets all eight, so a check you missed (or a fight you lost) can always
    be redone.

    Client-side, so it needs no disc change.

    The first release of this option could award the wrong boss's check: it
    identified fights by a 16-byte fingerprint of the boss's code, and two of
    those fingerprints turned out to be ordinary compiler boilerplate that
    occurs all over the game. That is fixed - fights are now identified by a
    256-byte window verified to occur exactly once on the entire disc, for all
    eight bosses, and a kill only counts if the client actually watched that
    boss's health bar fill first.

    An unrecognized fight still sends nothing rather than guessing, so the
    worst a surprise can do is leave a rematch check uncollected - consider
    that before placing must-have progression on these on a race seed.
    """
    display_name = "Rematch Checks"


class ReploidChecks(Toggle):
    """Rescuing an injured Reploid sends a check.

    Adds 14 locations: 6 in Squid Adler, 3 in Izzy Glow, 5 in The Skiver -
    the yellow injured Reploids you walk into for an extra life. (Duff
    McWhalen's submarine also spits out Reploids, but those are conjured by
    the mid-boss rather than placed in the stage, so they are not checks.)

    Reploids reappear every time you re-enter a stage, so nothing is ever
    permanently missed.

    You may notice your life counter dip by one or two as you approach a
    Reploid. That is deliberate. At the 9-life cap the game has no room to
    give you the life, so it silently discards the whole rescue - no life, no
    sound, no check - while still using the Reploid up for that visit, which
    is indistinguishable from a broken check. The client keeps just enough
    room free as you get near one (a little more where several sit close
    together) so the rescue always lands. Rescuing puts the lives straight
    back, so unless you walk away without taking them you end up exactly where
    you started.

    Client-side, so it needs no disc change.

    NEW in this release: Izzy Glow's and The Skiver's Reploids are verified
    on-screen; Squid Adler's six are shipped from disc data with the same
    signature but without an eyeball on each. If one of them misbehaves it
    will be fixed in a release - flag it if you see it.
    """
    display_name = "Reploid Checks"


# Options RandomizeOptions rolls. endgame_checks is deliberately absent (it
# only adds checks) and so are start_inventory_from_pool and randomize_options
# itself, and rematch_checks / reploid_checks for the same only-adds-checks
# reason. Kept next to the option so the two cannot drift apart.
RANDOMIZED_OPTIONS = (
    "goal", "boss_difficulty", "launch_odds", "text_skip", "pickupsanity",
    "boss_hp_randomization", "weapon_damage", "boss_damage",
    "secret_armors_in_pool",
    "stage_unlocks", "dna_parts_in_pool",
)


@dataclass
class MMX5Options(PerGameCommonOptions):
    start_inventory_from_pool: StartInventoryPool
    death_link: DeathLink
    exit_stage_anytime: ExitStageAnytime
    water_stage_speed: WaterStageSpeed
    randomize_options: RandomizeOptions
    goal: Goal
    boss_difficulty: BossDifficulty
    launch_odds: LaunchOdds
    text_skip: TextSkip
    pickupsanity: PickupSanity
    boss_hp_randomization: BossHPRandomization
    weapon_damage: WeaponDamage
    boss_damage: BossDamage
    stage_music: StageMusic
    starting_hp: StartingHp
    heart_tank_value: HeartTankValue
    secret_armors_in_pool: SecretArmorsInPool
    stage_unlocks: StageUnlocks
    endgame_checks: EndgameChecks
    rematch_checks: RematchChecks
    reploid_checks: ReploidChecks
    dna_parts_in_pool: DNAPartsInPool
    x_palette: XPalette
    zero_palette: ZeroPalette
    falcon_palette: FalconPalette
    gaea_palette: GaeaPalette
    ultimate_palette: UltimatePalette

