"""BizHawkClient for Mega Man X4 (PS1, NTSC-U, SLUS-00561).

How the disc and the client divide the work:

* THE GAME HANDS OUT NOTHING AP OWNS. Beating a Maverick, touching a tank, a
  Heart Tank or a capsule only leaves a record. Items come from here.
* RECORDS AND ITEMS ARE SEPARATE, so an item can be granted the moment it
  arrives without hiding the pickup it replaced.
* GRANTS ONLY EVER ADD. Every write is computed from the whole item list and
  ORed in (or raised to), so repeating one after a reconnect changes nothing and
  nothing the player has been shown is taken away.
* TANK, CAPSULE AND PICKUP RECORDS ARE NOT ON THE MEMORY CARD. They are written
  back here from what the server already has, or those pickups would come back
  after a restart.

Addresses are from the RAM map in the mmx4-ap-research repo.
"""
import logging
from typing import TYPE_CHECKING, NamedTuple

import worlds._bizhawk as bizhawk
from NetUtils import ClientStatus
from worlds._bizhawk.client import BizHawkClient

from . import disc, names
from .items import item_table
from .locations import location_table
from .pickups import INTRO_PICKUPS, PICKUPS

if TYPE_CHECKING:
    from worlds._bizhawk.context import BizHawkClientContext

logger = logging.getLogger("Client")

DOMAIN = "MainRAM"                  # 0x80xxxxxx is offset addr - 0x80000000

# ---- Engine state, which holds everything a save file does -------------------
ENGINE, ENGINE_LEN = 0x1721C0, 0x64
E_STATE = 0x00
E_STAGE, E_SECTION = 0x0C, 0x0D
E_REMATCH = 0x2E                    # 8 bytes; rematch flags in Final Weapon 2 only
E_SECRET_FORM = 0x37                # Ultimate Armor for X, Black Zero for Zero
E_CHARACTER = 0x43
E_LIVES = 0x44
E_MAX_HP = 0x46
E_ARMOR = 0x47
E_ARM_TYPE = 0x48
E_KILLS = 0x59                      # Mavericks beaten
E_HEARTS = 0x5A                     # low byte of the upgrades word
E_TANKS = 0x5B                      # high byte: tanks owned
E_STORY = 0x5F
E_AP_WEAPONS = 0x61                 # AP's own weapon list, copied to the player on spawn
E_TANK_RECORD = 0x63                # tanks touched, same bits as E_TANKS

STATE_STAGE_SELECT, STATE_STAGE, STATE_WEAPON_GET = 3, 6, 7
STATE_AFTER_STAGE, STATE_ENDING = 9, 0x0B
# The states in which the save data is real and settled.
TRUSTED_STATES = {STATE_STAGE_SELECT, STATE_STAGE, STATE_WEAPON_GET, STATE_AFTER_STAGE}

STAGE_MEMORIAL_HALL, STAGE_FINAL_1, STAGE_FINAL_2 = 9, 0xB, 0xC

STORY_INTRO_CLEAR = 2
# The two charge shots. The disc records which are owned, the save which is on.
BOTH_ARMS = 3
ARM_NAME = {1: "Stock Charge", 2: "Plasma Shot"}
STORY_STAGE_SELECT = 3
STORY_MEMORIAL_HALL = 4
STORY_SPACE_PORT = 7
STORY_FINAL_WEAPON_1 = 0x0A

# ---- The title screen's own mode. While idle it plays recorded demos, which
# load a whole save's worth of somebody else's progress into the engine state.
TITLE_MODE = 0x173C70
TITLE_MODE_DEMO = 2

# ---- The player object. Rebuilt on every load, so only valid inside a stage. -
PLAYER, PLAYER_LEN = 0x1418C8, 0xC0
P_STATE = 0x04
P_HP = 0x5C                         # 7 bits of HP; bit 7 is a hit flag
P_WEAPON = 0x93
P_ENERGY = 0xA8                     # one byte per weapon; slot 0 is the giga gauge
P_WEAPONS = 0xB9
PLAYER_NORMAL, PLAYER_DEAD = 1, 2
HP_KILL = 0x80                      # the exact value the damage check dies on

ENERGY_FULL = 0x30
LIVES_CAP = 9
# What the game's own pickups are worth.
FILLER_AMOUNT = {names.SMALL_LIFE_ENERGY: 4, names.LARGE_LIFE_ENERGY: 16,
                 names.SMALL_WEAPON_ENERGY: 4, names.LARGE_WEAPON_ENERGY: 16}

BLOCK, BLOCK_LEN = disc.AP_BLOCK - 0x80000000, disc.OFF_PICKUP_TABLE

ITEM_NAME = {data.code: name for name, data in item_table.items()}
LOCATION_NAME = {code: name for name, code in location_table.items()}

Write = tuple[int, bytes]


class Game(NamedTuple):
    """One frame's worth of the game."""
    engine: bytes
    player: bytes
    block: bytes
    title_mode: int

    @property
    def state(self) -> int:
        return self.engine[E_STATE]

    @property
    def is_demo(self) -> bool:
        return self.title_mode == TITLE_MODE_DEMO

    @property
    def trusted(self) -> bool:
        return not self.is_demo and self.state in TRUSTED_STATES

    @property
    def in_stage(self) -> bool:
        return not self.is_demo and self.state == STATE_STAGE

    @property
    def controllable(self) -> bool:
        """There is a live player who is neither dying nor beaming in or out."""
        return (self.in_stage and self.player[P_STATE] == PLAYER_NORMAL
                and self.player[P_HP] & 0x7F != 0)

    @property
    def signature(self) -> bytes:
        """Everything a check is read from. Must match on two polls running, so
        a half-loaded save is never believed."""
        e = self.engine
        return bytes((e[E_CHARACTER], e[E_STAGE], e[E_SECTION], e[E_KILLS], e[E_HEARTS],
                      e[E_STORY])) + e[E_REMATCH:E_REMATCH + 8]


def collected(game: Game) -> set[str]:
    """Every location this save and disc say is done."""
    e, block = game.engine, game.block
    found: set[str] = set()
    story, stage, section = e[E_STORY], e[E_STAGE], e[E_SECTION]
    is_x = e[E_CHARACTER] == names.X

    if story >= STORY_INTRO_CLEAR:
        # The intro is only ever played once, so what was missed there comes with it.
        found.add(names.INTRO_CLEAR)
        found.update(p.location for p in INTRO_PICKUPS)
    for name in names.STAGES:
        if e[E_KILLS] & names.STAGE_BIT[name]:
            found.add(names.boss_location(name))
        if e[E_HEARTS] & names.STAGE_BIT[name]:
            found.add(names.heart_location(name))
    for name, tank, bit in names.TANKS:
        if e[E_TANK_RECORD] & bit >> 8:
            found.add(names.tank_location(name, tank))
    for i, capsule in enumerate(names.CAPSULES):
        if block[disc.OFF_CAPSULE + i]:
            found.add(capsule)
    for pickup in PICKUPS:
        if block[disc.OFF_PICKUP_RECORD + pickup.index]:
            found.add(pickup.location)

    # Zero reaches the same story step from a video, with no fight.
    if is_x and story >= STORY_MEMORIAL_HALL:
        found.add(names.COLONEL_1)
    if story >= STORY_SPACE_PORT:
        found.add(names.COLONEL_2)
    # The second half of Final Weapon 1 only loads once Double or Iris is beaten.
    if story >= STORY_FINAL_WEAPON_1 or (
            game.in_stage and stage == STAGE_FINAL_1 and section == 1):
        found.add(names.DOUBLE if is_x else names.IRIS)
    if story >= STORY_FINAL_WEAPON_1:
        found.add(names.GENERAL)
    if game.in_stage and stage == STAGE_FINAL_2:
        for i, name in enumerate(names.REMATCH_ORDER):
            # Sigma's half only opens when all eight are down.
            if section == 1 or e[E_REMATCH + i]:
                found.add(names.rematch_location(name))
    return found


def grants(game: Game, items: dict[str, int], checked: set[str], slot_data: dict) -> list[Write]:
    """Writes that bring the game up to the items received and the checks the
    server already has. Empty when there is nothing to do."""
    e, block = game.engine, game.block
    writes: list[Write] = []

    def raise_to(base: int, offset: int, current: int, value: int) -> None:
        if value != current:
            writes.append((base + offset, bytes([value])))

    def add_bits(base: int, offset: int, current: int, bits: int) -> None:
        raise_to(base, offset, current, current | bits)

    # --- records the memory card does not keep ---
    record = sum(bit >> 8 for stage, tank, bit in names.TANKS
                 if names.tank_location(stage, tank) in checked)
    add_bits(ENGINE, E_TANK_RECORD, e[E_TANK_RECORD], record)
    for i, capsule in enumerate(names.CAPSULES):
        at = disc.OFF_CAPSULE + i
        if capsule in checked and not block[at]:
            writes.append((BLOCK + at, b"\x01"))
    for pickup in PICKUPS:
        at = disc.OFF_PICKUP_MODE + pickup.index
        if pickup.location in checked and not block[at]:
            writes.append((BLOCK + at, b"\x01"))       # an ordinary pickup from now on

    # --- stages ---
    if slot_data.get("stage_unlocks"):
        access = block[disc.OFF_ACCESS]
        for stage in names.STAGES:
            if items.get(names.access_item(stage)):
                access |= names.STAGE_BIT[stage]
        raise_to(BLOCK, disc.OFF_ACCESS, block[disc.OFF_ACCESS], access)
        raise_to(BLOCK, disc.OFF_GREY, block[disc.OFF_GREY], ~access & 0xFF)

    # --- weapons ---
    # Never in the intro: with Soul Body, Zero's jump slash becomes an attack the
    # intro boss ignores.
    if e[E_STORY] >= STORY_STAGE_SELECT:
        weapons = sum(names.WEAPON_BIT[w] for w in names.WEAPONS if items.get(w))
        add_bits(ENGINE, E_AP_WEAPONS, e[E_AP_WEAPONS], weapons)
        # The player's own copy, so a weapon works at once. Only during play: the
        # weapon-get screen compares this byte to decide whether to open the endgame.
        if game.controllable:
            add_bits(PLAYER, P_WEAPONS, game.player[P_WEAPONS], weapons)

    # --- armor, which the game applies the next time X spawns ---
    armor = arms = 0
    for part in names.ARMOR_PARTS:
        if items.get(part):
            armor |= names.ARMOR_BIT[part]
            arms |= names.ARM_TYPE.get(part, 0)
    if items.get(names.ULTIMATE_ARMOR):     # comes complete, with the Plasma Shot
        armor, arms = 0x0F, arms | names.ARM_TYPE[names.ARMOR_PLASMA]
    if items.get(names.ULTIMATE_ARMOR) or items.get(names.BLACK_ZERO):
        raise_to(ENGINE, E_SECRET_FORM, e[E_SECRET_FORM], e[E_SECRET_FORM] or 1)
    if armor:
        add_bits(ENGINE, E_ARMOR, e[E_ARMOR], armor)
    if arms:
        add_bits(BLOCK, disc.OFF_ARMS, block[disc.OFF_ARMS], arms)
        # With both, Select on the stage select chooses; leave that alone.
        if not e[E_ARM_TYPE] & arms:
            raise_to(ENGINE, E_ARM_TYPE, e[E_ARM_TYPE], arms & -arms)

    # --- tanks and life ---
    subs = items.get(names.SUB_TANK, 0)
    tanks = (0x10 if subs >= 1 else 0) | (0x20 if subs >= 2 else 0)
    tanks |= 0x40 if items.get(names.W_TANK) else 0
    tanks |= 0x80 if items.get(names.EX_TANK) else 0
    add_bits(ENGINE, E_TANKS, e[E_TANKS], tanks)
    max_hp = min(disc.MAX_LIFE, _setting(slot_data, "starting_hp", 32)
                 + _setting(slot_data, "heart_tank_value", 2) * min(8, items.get(names.HEART_TANK, 0)))
    raise_to(ENGINE, E_MAX_HP, e[E_MAX_HP], max(max_hp, e[E_MAX_HP]))
    return writes


def _setting(slot_data: dict, key: str, default: int) -> int:
    """Slot data comes from the server and may be older or newer than this client."""
    value = slot_data.get(key, default)
    return max(0, min(disc.MAX_LIFE, value)) if isinstance(value, int) else default


class MMX4Client(BizHawkClient):
    game = names.GAME
    system = "PSX"
    patch_suffix = ".apx4"

    def __init__(self) -> None:
        super().__init__()
        self._reset()

    def _reset(self) -> None:
        self.told: set[str] = set()             # one-time messages already shown
        self.last_signature: bytes | None = None
        # Locations already done in the save that are not being sent, because this
        # may be a save from another seed. None until the server has answered.
        self.held: set[str] | None = None
        # How many received items the filler grants have worked through. Starts at
        # whatever is there on connect: a refill missed is better than one repeated.
        self.filler_cursor: int | None = None
        self.banked_lives = 0
        self.arm_told: int | None = None        # the arm part last named to the player
        self.kill_pending = False
        # True means "this death is accounted for". Starts True so that attaching
        # to a player who is already dying sends nothing.
        self.death_seen = True

    def _tell_once(self, key: str, level: int, message: str, *args: object) -> None:
        if key not in self.told:
            self.told.add(key)
            logger.log(level, message, *args)

    async def validate_rom(self, ctx: "BizHawkClientContext") -> bool:
        try:
            (signature,) = await bizhawk.read(
                ctx.bizhawk_ctx, [(BLOCK, len(disc.SIGNATURE), DOMAIN)])
        except bizhawk.RequestFailedError:
            return False
        if signature != disc.SIGNATURE:
            return False
        ctx.game = self.game
        ctx.items_handling = 0b111
        ctx.want_slot_data = True
        self._reset()
        return True

    def on_package(self, ctx: "BizHawkClientContext", cmd: str, args: dict) -> None:
        if cmd == "Connected":
            self.held = None
            self.told.clear()
        elif cmd == "Bounced" and "DeathLink" in args.get("tags", ()):
            # Our own death comes back to us as well.
            if (args.get("data") or {}).get("source") != ctx.player_names.get(ctx.slot):
                self.kill_pending = True

    # ---- the watcher ---------------------------------------------------------
    async def game_watcher(self, ctx: "BizHawkClientContext") -> None:
        if ctx.server is None or ctx.slot is None or ctx.slot_data is None:
            return
        try:
            engine, player, block, title = await bizhawk.read(ctx.bizhawk_ctx, [
                (ENGINE, ENGINE_LEN, DOMAIN), (PLAYER, PLAYER_LEN, DOMAIN),
                (BLOCK, BLOCK_LEN, DOMAIN), (TITLE_MODE, 1, DOMAIN)])
            await self._update(ctx, Game(engine, player, block, title[0]))
        except bizhawk.RequestFailedError:
            return

    async def _update(self, ctx: "BizHawkClientContext", game: Game) -> None:
        if not self._right_disc(ctx, game):
            return
        ending = (not game.is_demo and game.state == STATE_ENDING
                  and game.engine[E_STAGE] == STAGE_FINAL_2)
        settled = game.trusted and game.signature == self.last_signature
        self.last_signature = game.signature if game.trusted else None
        if (game.trusted or ending) and not self._right_character(ctx, game):
            return

        await self._death_link(ctx, game)

        # Reached only by beating Sigma's last form, and held through the credits.
        if ending and not ctx.finished_game:
            ctx.finished_game = True
            await ctx.send_msgs([{"cmd": "StatusUpdate", "status": ClientStatus.CLIENT_GOAL}])

        if not settled:
            return
        # Only what this seed has. A location it lacks can never be checked, and would
        # pass for new progress for ever, which is what lets held checks go.
        found = {name for name in collected(game) if location_table[name] in ctx.server_locations}
        checked = {LOCATION_NAME[code] for code in ctx.checked_locations if code in LOCATION_NAME}
        if await self._resolve_held(ctx, found, checked):
            await ctx.check_locations({location_table[name] for name in found - self.held})

        items: dict[str, int] = {}
        for item in ctx.items_received:
            name = ITEM_NAME.get(item.item)
            if name:
                items[name] = items.get(name, 0) + 1
        writes = grants(game, items, checked, ctx.slot_data)
        if writes:
            # Dropped if the game has moved on since it was read; the next poll retries.
            guards = [(ENGINE + E_STATE, [game.state], DOMAIN),
                      (ENGINE + E_CHARACTER, [game.engine[E_CHARACTER]], DOMAIN),
                      (ENGINE + E_STORY, [game.engine[E_STORY]], DOMAIN)]
            if game.controllable:
                guards.append((PLAYER + P_STATE, [PLAYER_NORMAL], DOMAIN))
            await bizhawk.guarded_write(
                ctx.bizhawk_ctx, [(at, data, DOMAIN) for at, data in writes], guards)
        await self._filler(ctx, game)
        await self._name_arm(ctx, game)

    def _right_disc(self, ctx: "BizHawkClientContext", game: Game) -> bool:
        if game.block[:len(disc.SIGNATURE)] != disc.SIGNATURE:
            return False                        # resetting, or still loading
        identity = game.block[disc.OFF_IDENTITY:disc.OFF_IDENTITY + disc.IDENTITY_LEN]
        if identity == disc.seed_identity(ctx.server_seed_name or "", ctx.slot):
            return True
        self._tell_once("disc", logging.ERROR,
                        "MMX4: this disc was made for a different seed or slot, so nothing will be "
                        "sent or received. Open the .apx4 file that belongs to this seed and slot.")
        return False

    def _right_character(self, ctx: "BizHawkClientContext", game: Game) -> bool:
        want = ctx.slot_data.get("character", names.X)
        if game.engine[E_CHARACTER] == want:
            self.told.discard("character")
            return True
        self._tell_once("character", logging.ERROR,
                        "MMX4: this seed is for %s, but this save file is %s's, so nothing will be "
                        "sent or received. Start a new game as %s.",
                        names.CHARACTER_NAME[want],
                        names.CHARACTER_NAME.get(game.engine[E_CHARACTER], "somebody else"),
                        names.CHARACTER_NAME[want])
        return False

    # ---- telling this seed's save from another's -----------------------------
    async def _resolve_held(self, ctx: "BizHawkClientContext", found: set[str],
                            checked: set[str]) -> bool:
        """True once it is decided which finished locations may be sent.

        A save full of progress on a slot the server knows nothing about is
        either offline play or a memory card copied from another seed, and
        sending the second kind releases other players' items. So those
        locations are held until the player earns one that is not among them.

        The held set lives on the server, because a decision re-made after every
        restart would let the held checks out the moment anything was checked.
        """
        key = f"mmx4_held_{ctx.team}_{ctx.slot}"
        ctx.set_notify(key)
        if key not in ctx.stored_data:
            return False                        # still waiting for the answer
        if self.held is None:
            stored = ctx.stored_data[key]
            if stored is not None:
                self.held = {LOCATION_NAME[code] for code in stored if code in LOCATION_NAME}
            else:
                self.held = set() if checked else set(found)
                await self._store_held(ctx, key)
            if self.held:
                logger.warning(
                    "MMX4: this save already has %d finished location(s) the server has never seen "
                    "from this slot. They are held back in case the save is from another seed. If it "
                    "is the right one, just play on: they are sent with your next check.",
                    len(self.held))
        if self.held and found - self.held - checked:
            logger.info("MMX4: sending the %d location(s) held back earlier.", len(self.held))
            self.held = set()
            await self._store_held(ctx, key)
        return True

    async def _name_arm(self, ctx: "BizHawkClientContext", game: Game) -> None:
        """With both arm parts owned, Select on the stage select swaps them, and the
        game shows nowhere which one is on."""
        if game.block[disc.OFF_ARMS] != BOTH_ARMS:
            self.arm_told = None
            return
        arm = game.engine[E_ARM_TYPE]
        if arm == self.arm_told or arm not in ARM_NAME:
            return
        message = "Charge shot: " + ARM_NAME[arm]
        if self.arm_told is None:
            message += " (Select on the stage select changes it)"
        self.arm_told = arm
        logger.info("MMX4: %s", message)
        await bizhawk.display_message(ctx.bizhawk_ctx, message)

    async def _store_held(self, ctx: "BizHawkClientContext", key: str) -> None:
        codes = sorted(location_table[name] for name in self.held or ())
        await ctx.send_msgs([{"cmd": "Set", "key": key, "default": None, "want_reply": False,
                              "operations": [{"operation": "replace", "value": codes}]}])

    # ---- one-off refills -----------------------------------------------------
    async def _filler(self, ctx: "BizHawkClientContext", game: Game) -> None:
        """Refills and lives received since connecting, each applied once and in
        order. A refill waits for a live player; a life above the cap is banked."""
        if self.filler_cursor is None:
            self.filler_cursor = len(ctx.items_received)
        cursor, banked = self.filler_cursor, self.banked_lives
        e, player = game.engine, game.player
        lives = e[E_LIVES]
        hp, energy = player[P_HP] & 0x7F, bytearray(player[P_ENERGY:P_ENERGY + 9])

        while cursor < len(ctx.items_received):
            name = ITEM_NAME.get(ctx.items_received[cursor].item)
            if name == names.EXTRA_LIFE:
                banked += 1
            elif name in FILLER_AMOUNT:
                if not game.controllable:
                    break
                amount = FILLER_AMOUNT[name]
                if name in (names.SMALL_LIFE_ENERGY, names.LARGE_LIFE_ENERGY):
                    hp = max(hp, min(e[E_MAX_HP], hp + amount))
                else:
                    slot = _energy_slot(player, energy)
                    energy[slot] = max(energy[slot], min(ENERGY_FULL, energy[slot] + amount))
            cursor += 1
        # A signed counter: anything outside 0..cap is not a number of lives.
        if banked and lives < LIVES_CAP:
            paid = min(banked, LIVES_CAP - lives)
            lives += paid
            banked -= paid

        writes: list[tuple[int, bytes, str]] = []
        guards = [(ENGINE + E_STATE, [game.state], DOMAIN),
                  (ENGINE + E_LIVES, [e[E_LIVES]], DOMAIN)]
        if lives != e[E_LIVES]:
            writes.append((ENGINE + E_LIVES, bytes([lives]), DOMAIN))
        if hp != player[P_HP] & 0x7F:
            writes.append((PLAYER + P_HP, bytes([hp | player[P_HP] & 0x80]), DOMAIN))
            guards.append((PLAYER + P_HP, [player[P_HP]], DOMAIN))
        if energy != player[P_ENERGY:P_ENERGY + 9]:
            writes.append((PLAYER + P_ENERGY, bytes(energy), DOMAIN))
            guards.append((PLAYER + P_ENERGY, player[P_ENERGY:P_ENERGY + 9], DOMAIN))
        # Not counted as applied unless it was: these are the only grants that
        # cannot simply be repeated.
        if not writes or await bizhawk.guarded_write(ctx.bizhawk_ctx, writes, guards):
            self.filler_cursor, self.banked_lives = cursor, banked

    # ---- DeathLink -----------------------------------------------------------
    async def _death_link(self, ctx: "BizHawkClientContext", game: Game) -> None:
        if not ctx.slot_data.get("death_link"):
            self.kill_pending = False
            return
        if "DeathLink" not in ctx.tags:
            await ctx.update_death_link(True)
        kill, self.kill_pending = self.kill_pending, False
        if not game.in_stage:
            return                              # a kill with nobody to hit is dropped
        if game.player[P_STATE] == PLAYER_DEAD:
            if not self.death_seen:
                self.death_seen = True
                await ctx.send_death(
                    f"{names.CHARACTER_NAME.get(game.engine[E_CHARACTER], 'X')} was destroyed.")
        elif game.controllable:
            self.death_seen = False
            if kill and await bizhawk.guarded_write(
                    ctx.bizhawk_ctx, [(PLAYER + P_HP, [HP_KILL], DOMAIN)],
                    [(ENGINE + E_STATE, [STATE_STAGE], DOMAIN),
                     (PLAYER + P_STATE, [PLAYER_NORMAL], DOMAIN)]):
                self.death_seen = True          # not to be sent back out


def _energy_slot(player: bytes, energy: bytearray) -> int:
    """Where weapon energy goes: the weapon in hand, or with none selected the
    emptiest one owned, as the game's own pickups do. Slot 0 is the giga gauge."""
    if 1 <= player[P_WEAPON] <= 8:
        return player[P_WEAPON]
    owned = [i for i in range(1, 9) if player[P_WEAPONS] >> (i - 1) & 1]
    return min([0, *owned], key=lambda i: energy[i])
