"""The disc image: finding the game's program on it, and patching it in place.

Everything this world changes is inside SLUS_005.61, so an image is accepted by
that file's contents and not by the image's own checksum: dumps of the same
release can differ in padding and still hold the same game.

Every touched sector gets its EDC/ECC rebuilt. Without that an emulator corrects
the edits straight back to the original bytes and the patch silently does
nothing.
"""
import hashlib
from typing import BinaryIO, Callable, Iterable, NamedTuple

from . import names, palettes, tables
from .patch_data import BASE_EDITS, HOOK_ADDR, HOOK_CODE, OPTION_EDITS
from .pickups import PICKUPS

SECTOR_RAW = 2352
SYNC = b"\x00" + b"\xff" * 10 + b"\x00"
USER_OFF, USER_LEN = 24, 2048           # Mode 2 Form 1

EXE_NAME = b"SLUS_005.61;1"
EXE_SIZE = 1179648
EXE_SHA1 = "213733031136d095ca275d6957695aa25011cfa5"
EXE_HEADER, EXE_BASE = 0x800, 0x80010000

# ---- the AP block ------------------------------------------------------------
# State the game and the client share, in the same dead table as the hooks.
AP_BLOCK = 0x800F0C00
AP_BLOCK_LEN = 0x100
SIGNATURE = b"MMX4AP\x00\x01"           # last byte: layout version
OFF_IDENTITY, IDENTITY_LEN = 0x10, 32   # which seed and slot this disc is for
OFF_ACCESS = 0x30                       # stages that can be entered, by stage bit
OFF_ARMS = 0x31                         # arm parts owned: 1 Stock Charge, 2 Plasma Shot
OFF_GREY = 0x32                         # stage select portraits to grey out
OFF_CAPSULE = 0x38                      # 8 bytes by capsule id, nonzero = touched
OFF_PICKUP_MODE = 0x40                  # 48 bytes: 0 = a check, 1 = an ordinary pickup
OFF_PICKUP_RECORD = 0x70                # 48 bytes: 1 = touched
OFF_PICKUP_TABLE = 0xA0                 # u16 low halves of the placement addresses

# Tables after the block: zero means "as in the base game".
BOSS_HP_TABLE = AP_BLOCK + 0x100        # full life, by main object id
BOSS_ATTACK_TABLE = AP_BLOCK + 0x150    # damage dealt in 32nds, by main object id
OPTION_TABLES_LEN = 0x1A4 - 0x100
RECOLOR_TABLE = AP_BLOCK - 0x400        # {archive, count, count x {byte offset, colour}}
RECOLOR_LEN = 0x400

ALL_STAGES = 0xFF
START_LIFE_SITE = 0x8001FBC0            # li v0, 32 in the new-game setup
MAX_LIFE = 126                          # 127 counts up to the value that means death


class SeedData(NamedTuple):
    """What a patch file carries: plain facts about the seed.

    The edits themselves are not stored, so opening an old patch with a newer
    version of this world picks up fixes to the patch without a new seed.
    """
    identity: str                       # hex, see seed_identity()
    options: list[str]                  # keys of OPTION_EDITS
    pickupsanity: bool
    starting_access: int
    # Everything below was added after the first version, so it needs a default:
    # an older patch file does not have it.
    starting_life: int = 32
    boss_life: dict[str, int] = {}          # by name in tables.BOSSES
    boss_attack: dict[str, float] = {}      # by name in tables.BOSSES
    weapon_scale: dict[str, float] = {}     # by name in tables.WEAPON_ATTACKS
    weaknesses: dict[str, list[int]] = {}   # Maverick -> which weapon slot each slot copies
    music: dict[str, str] = {}              # place -> theme
    character: int = 0
    palettes: dict[str, str] = {}           # by name in palettes.TARGETS -> preset
    # Seeds made before 0.2.0 have no locations for the intro's three pickups.
    intro_pickups: bool = False


def seed_identity(seed_name: str, slot: int) -> bytes:
    """Ties a disc to one slot of one multiworld. The client recomputes it from
    what the server says and stays out of a disc that belongs to another seed."""
    return hashlib.sha256(f"{seed_name}/{slot}".encode()).digest()


def ap_block(seed: SeedData) -> bytes:
    block = bytearray(AP_BLOCK_LEN)
    block[:len(SIGNATURE)] = SIGNATURE
    identity = bytes.fromhex(seed.identity)
    if len(identity) != IDENTITY_LEN:
        raise ValueError(f"seed identity is {len(identity)} bytes, expected {IDENTITY_LEN}")
    block[OFF_IDENTITY:OFF_IDENTITY + IDENTITY_LEN] = identity
    block[OFF_ACCESS] = seed.starting_access
    block[OFF_GREY] = ~seed.starting_access & 0xFF
    for pickup in PICKUPS:
        check = seed.pickupsanity and (seed.intro_pickups or pickup.stage != names.INTRO)
        block[OFF_PICKUP_MODE + pickup.index] = 0 if check else 1
        at = OFF_PICKUP_TABLE + 2 * pickup.index
        block[at:at + 2] = (pickup.address & 0xFFFF).to_bytes(2, "little")
    return bytes(block)


def option_tables(seed: SeedData) -> bytes:
    out = bytearray(OPTION_TABLES_LEN)
    for name, life in seed.boss_life.items():
        out[tables.BOSSES[name].object_id] = life
    for name, scale in seed.boss_attack.items():
        out[BOSS_ATTACK_TABLE - BOSS_HP_TABLE + tables.BOSSES[name].object_id] = round(scale * 32)
    return bytes(out)


def recolor_table(recolor: dict[int, list[tuple[int, int]]]) -> bytes:
    out = bytearray()
    for archive, pairs in recolor.items():
        out += archive.to_bytes(2, "little") + len(pairs).to_bytes(2, "little")
        for offset, colour in pairs:
            out += offset.to_bytes(2, "little") + colour.to_bytes(2, "little")
    if len(out) + 4 > RECOLOR_LEN:
        raise ValueError("too many recoloured entries")
    return bytes(out.ljust(RECOLOR_LEN, b"\0"))


def scale_damage(damage: int, scale: float) -> int:
    """Never zero, and never into the values that mean an instant kill."""
    return max(1, min(tables.INSTANT_KILL - 1, int(damage * scale + 0.5)))


def damage_edits(seed: SeedData, read: Callable[[int, int], bytes]) -> list[tuple[str, int, bytes]]:
    """The damage tables that change, worked out from the ones on the disc.

    Weaknesses move first and the scale is applied to what a weapon ends up
    with. Only real damage is scaled: "bounces off", "ignored" and instant kills
    stay what they are.
    """
    if not seed.weapon_scale and not seed.weaknesses:
        return []
    scale_of = {attack: seed.weapon_scale[weapon] for weapon, attacks in tables.WEAPON_ATTACKS.items()
                if weapon in seed.weapon_scale for attack in attacks}
    slots = tables.WEAKNESS_SLOTS[seed.character]
    maverick = {address: name for name, address in tables.MAVERICK_DAMAGE.items()}
    out = []
    for address in tables.DAMAGE_TABLES:
        old = read(address, tables.DAMAGE_TABLE_LEN)
        new = bytearray(old)
        for slot, source in enumerate(seed.weaknesses.get(maverick.get(address, ""), [])):
            for into, from_ in zip(slots[slot], slots[source]):
                new[2 * into:2 * into + 2] = old[2 * from_:2 * from_ + 2]
        for attack, scale in scale_of.items():
            reaction, damage = new[2 * attack], new[2 * attack + 1]
            if reaction not in (tables.REACTION_BOUNCE, tables.REACTION_IGNORE) \
                    and 0 < damage < tables.INSTANT_KILL:
                new[2 * attack + 1] = scale_damage(damage, scale)
        if new != old:
            out.append((f"damage table 0x{address:08X}", address, bytes(new)))
    return out


def value_edits(seed: SeedData, read: Callable[[int, int], bytes]) -> list[tuple[str, int, bytes]]:
    """Edits that carry a rolled number rather than being on or off."""
    out = damage_edits(seed, read)
    if seed.starting_life != 32:
        out.append(("starting life", START_LIFE_SITE, bytes([seed.starting_life])))
    for name, life in seed.boss_life.items():
        for site in tables.BOSSES[name].fill_sites:
            if read(site, 2) != bytes([tables.BOSS_LIFE, 0]):
                raise ValueError(f"{name}'s life is not where it should be")
            out.append((f"{name}'s life", site, bytes([life])))
    for place, theme in seed.music.items():
        for stage, section in tables.MUSIC_PLACES[place]:
            # both characters' entries: only this seed's one is ever read
            out.append((f"music: {place}", tables.MUSIC_TABLE + 8 * stage + 4 * section,
                        bytes(tables.THEMES[theme]) * 2))
    if seed.boss_life or seed.boss_attack:
        out.append(("option tables", BOSS_HP_TABLE, option_tables(seed)))
    recolor = palettes.recolor_pairs(seed.palettes)
    if recolor:
        out.append(("recolour table", RECOLOR_TABLE, recolor_table(recolor)))
    return out


def build_edits(seed: SeedData, read: Callable[[int, int], bytes]) -> list[tuple[str, int, bytes]]:
    """[(label, RAM address, bytes)] for this seed. Refuses overlapping edits.
    `read(address, length)` answers from the original program."""
    declared = list(BASE_EDITS)
    options = list(seed.options)
    if palettes.recolor_pairs(seed.palettes):
        options += [group for group in ("archive_id", "recolor") if group not in options]
    for option in options:
        declared += OPTION_EDITS[option]
    edits = [(label, addr, bytes.fromhex(new)) for label, addr, _old, new in declared]
    edits.append(("hook code", HOOK_ADDR, bytes.fromhex(HOOK_CODE)))
    edits.append(("AP block", AP_BLOCK, ap_block(seed)))
    edits += value_edits(seed, read)
    owner: dict[int, str] = {}
    for label, addr, data in edits:
        for at in range(addr, addr + len(data)):
            if at in owner:
                raise ValueError(f"{label!r} and {owner[at]!r} both write 0x{at:08X}")
            owner[at] = label
    return edits


# ---- reading an image --------------------------------------------------------
class WrongImage(ValueError):
    """The file is not a disc this world can patch. The message says why."""


def _sector(image: BinaryIO, lba: int) -> bytes:
    image.seek(lba * SECTOR_RAW)
    raw = image.read(SECTOR_RAW)
    if len(raw) != SECTOR_RAW:
        raise WrongImage("The file ends too early to be a complete disc image.")
    return raw


def _user(image: BinaryIO, lba: int, length: int) -> bytes:
    out = bytearray()
    while len(out) < length:
        out += _sector(image, lba + len(out) // USER_LEN)[USER_OFF:USER_OFF + USER_LEN]
    return bytes(out[:length])


def find_exe(image: BinaryIO) -> int:
    """The sector SLUS_005.61 starts at, after checking it is the original."""
    image.seek(0)
    if image.read(len(SYNC)) != SYNC:
        raise WrongImage(
            "This is not a raw disc image. Choose the large .bin file (2352-byte sectors), "
            "not a .cue, .iso, .ecm, .chd or archive.")
    volume = _user(image, 16, USER_LEN)
    if volume[1:6] != b"CD001":
        raise WrongImage("The disc image has no readable file system.")
    root = volume[156:190]
    listing = _user(image, int.from_bytes(root[2:6], "little"), int.from_bytes(root[10:14], "little"))
    at = 0
    lba = None
    while at < len(listing):
        size = listing[at]
        if size == 0:                       # records never cross a sector
            at = (at // USER_LEN + 1) * USER_LEN
            continue
        record = listing[at:at + size]
        if record[33:33 + record[32]] == EXE_NAME:
            lba = int.from_bytes(record[2:6], "little")
            break
        at += size
    if lba is None:
        raise WrongImage("This disc is not Mega Man X4 (USA): it has no SLUS_005.61 on it.")
    exe = _user(image, lba, EXE_SIZE)
    if hashlib.sha1(exe).hexdigest() != EXE_SHA1:
        if exe[EXE_HEADER + AP_BLOCK - EXE_BASE:].startswith(SIGNATURE[:6]):
            raise WrongImage(
                "This disc was already patched by this world, for an earlier seed. Choose your "
                "original disc image instead. The patched one still works for its own seed.")
        raise WrongImage(
            "This is Mega Man X4 (USA), but its program file has been modified. Choose an "
            "untouched disc image.")
    return lba


# ---- writing one -------------------------------------------------------------
def disc_offset(exe_lba: int, addr: int) -> int:
    offset = EXE_HEADER + addr - EXE_BASE
    if not EXE_HEADER <= offset < EXE_SIZE:
        raise ValueError(f"0x{addr:08X} is outside the program")
    sector, within = divmod(offset, USER_LEN)
    return (exe_lba + sector) * SECTOR_RAW + USER_OFF + within


def program_reader(image: BinaryIO, exe_lba: int) -> Callable[[int, int], bytes]:
    exe = _user(image, exe_lba, EXE_SIZE)

    def read(addr: int, length: int) -> bytes:
        at = EXE_HEADER + addr - EXE_BASE
        if not EXE_HEADER <= at <= EXE_SIZE - length:
            raise ValueError(f"0x{addr:08X} is outside the program")
        return exe[at:at + length]
    return read


def apply_edits(image: BinaryIO, exe_lba: int, edits: Iterable[tuple[str, int, bytes]]) -> list[int]:
    """Write the edits into an open image and rebuild every touched sector.
    Returns the sectors written."""
    sectors: dict[int, bytearray] = {}
    for _label, addr, data in edits:
        for i, value in enumerate(data):
            lba, within = divmod(disc_offset(exe_lba, addr + i), SECTOR_RAW)
            if lba not in sectors:
                sectors[lba] = bytearray(_sector(image, lba))
            sectors[lba][within] = value
    for lba, sector in sorted(sectors.items()):
        regenerate(sector)
        image.seek(lba * SECTOR_RAW)
        image.write(sector)
    return sorted(sectors)


# ---- Mode 2 Form 1 EDC/ECC ---------------------------------------------------
_ecc_f, _ecc_b, _edc = [0] * 256, [0] * 256, [0] * 256
for _i in range(256):
    _j = ((_i << 1) ^ (0x11D if (_i & 0x80) else 0)) & 0xFF
    _ecc_f[_i] = _j
    _ecc_b[_i ^ _j] = _i
    _e = _i
    for _ in range(8):
        _e = (_e >> 1) ^ (0xD8018001 if (_e & 1) else 0)
    _edc[_i] = _e


def _ecc_block(sector: bytearray, major_count: int, minor_count: int,
               major_mult: int, minor_inc: int, dest: int) -> None:
    size = major_count * minor_count
    for major in range(major_count):
        index = (major >> 1) * major_mult + (major & 1)
        ecc_a = ecc_b = 0
        for _ in range(minor_count):
            temp = 0 if index < 4 else sector[0xC + index]   # the header counts as zero
            index += minor_inc
            if index >= size:
                index -= size
            ecc_a ^= temp
            ecc_b ^= temp
            ecc_a = _ecc_f[ecc_a]
        ecc_a = _ecc_b[_ecc_f[ecc_a] ^ ecc_b]
        sector[dest + major] = ecc_a
        sector[dest + major + major_count] = ecc_a ^ ecc_b


def regenerate(sector: bytearray) -> None:
    if sector[15] != 2 or sector[18] & 0x20:
        raise ValueError("not a Mode 2 Form 1 sector")
    edc = 0
    for value in sector[0x10:0x818]:
        edc = (edc >> 8) ^ _edc[(edc ^ value) & 0xFF]
    sector[0x818:0x81C] = edc.to_bytes(4, "little")
    _ecc_block(sector, 86, 24, 2, 86, 0x81C)
    _ecc_block(sector, 52, 43, 86, 88, 0x8C8)
