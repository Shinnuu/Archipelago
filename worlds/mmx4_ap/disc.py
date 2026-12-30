"""The disc image: finding the game's program on it, and patching it in place.

Everything this world changes is inside SLUS_005.61, so an image is accepted by
that file's contents and not by the image's own checksum: dumps of the same
release can differ in padding and still hold the same game.

Every touched sector gets its EDC/ECC rebuilt. Without that an emulator corrects
the edits straight back to the original bytes and the patch silently does
nothing.
"""
import hashlib
from typing import BinaryIO, Iterable, NamedTuple

from . import names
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

ALL_STAGES = 0xFF


class SeedData(NamedTuple):
    """What a patch file carries: plain facts about the seed.

    The edits themselves are not stored, so opening an old patch with a newer
    version of this world picks up fixes to the patch without a new seed.
    """
    identity: str                       # hex, see seed_identity()
    options: list[str]                  # keys of OPTION_EDITS
    pickupsanity: bool
    starting_access: int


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
        check = seed.pickupsanity and pickup.stage != names.INTRO
        block[OFF_PICKUP_MODE + pickup.index] = 0 if check else 1
        at = OFF_PICKUP_TABLE + 2 * pickup.index
        block[at:at + 2] = (pickup.address & 0xFFFF).to_bytes(2, "little")
    return bytes(block)


def build_edits(seed: SeedData) -> list[tuple[str, int, bytes]]:
    """[(label, RAM address, bytes)] for this seed. Refuses overlapping edits."""
    declared = list(BASE_EDITS)
    for option in seed.options:
        declared += OPTION_EDITS[option]
    edits = [(label, addr, bytes.fromhex(new)) for label, addr, _old, new in declared]
    edits.append(("hook code", HOOK_ADDR, bytes.fromhex(HOOK_CODE)))
    edits.append(("AP block", AP_BLOCK, ap_block(seed)))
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
