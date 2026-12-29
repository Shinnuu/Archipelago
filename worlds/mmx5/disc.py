"""Disc model for the Mega Man X5 AP patch (NTSC-U SLUS-01334, Mode2 Form1).

Self-contained: PS1-RAM-address -> raw .bin offset mapping, Mode2 Form1
EDC/ECC regeneration, and the AP basepatch edit list. Everything the patch
does to the image funnels through apply_basepatch() so that parity
regeneration ALWAYS runs last over every touched sector - BizHawk's disc
layer error-corrects un-reparitied edits back to vanilla
(mmx5-overlay-findings.md §9.0 documents the live failure).

Research provenance for every address lives in the project's research notes
(mmx5-overlay-findings.md, mmx5-ram-notes.md - found in worlds/mmx5/docs/ on
the author's fork: github.com/Shinnuu/Archipelago, branch mmx5-apworld); this
module only carries what the shipping patch needs.
"""
from collections.abc import Iterable

SECTOR_RAW = 2352
USER_OFF = 24          # Mode2 Form1: 12 sync + 4 header + 8 subheader
USER_LEN = 2048

# (name, ram_start, ram_end_exclusive, first .bin sector, offset of ram_start
# in that sector's user data). SLUS text/data begins at sector 23433 (23432 is
# the 2048-byte PS-EXE header); the results-screen overlay module streams from
# sector 24073 to its EXE-descriptor dest 0x800EE970.
REGIONS: list[tuple[str, int, int, int, int]] = [
    ("SLUS exe", 0x80010000, 0x80092000, 23433, 0),
    ("results overlay", 0x800EE970, 0x800F9000, 24073, 0),
    # Hub module. Loads at the SAME RAM base as the results overlay from a
    # DIFFERENT sector - so a RAM address alone does not identify the code, and
    # every edit here must name its region explicitly. Base back-computed from
    # a unique disc scan for the story-chapter function's bytes (RAM 0x800EEF14
    # -> sector 24048 user offset 0x05A4), then confirmed by comparing all
    # 0x140 bytes of that function against ramdump_hub_f22905.bin: exact match.
    ("hub overlay", 0x800EE970, 0x800F9000, 24048, 0),
    # Enigma firing cutscene: the ENIGMA's launch resolver (the shuttle has its
    # own, in the hub overlay and the shuttle overlay below); mapping disc-scan
    # verified (RAM 0x800FA000 = sector 24319 user offset 0).
    ("launch overlay", 0x800FA000, 0x800FB000, 24319, 0),
    # Failed-Enigma cutscene, then the shuttle cutscene. Both load at the
    # launch overlay's RAM base from their own sectors, 3 apart.
    ("enigma fallout overlay", 0x800FA000, 0x800FB000, 24322, 0),
    ("shuttle overlay", 0x800FA000, 0x800FB000, 24325, 0),
    # Duff McWhalen's STAGE overlay - ROCK_X5.BIN chunk 4, container sector 94,
    # so absolute disc sector 23693 + 94. Loads at 0x800EE970 like every stage
    # module, i.e. the SAME base as the results and hub overlays above: three
    # different code images, one RAM address. Verified by reading the
    # autoscroll instruction's own bytes out of this chunk in the vanilla
    # image (`ori $v1,$zero,0x8000` at chunk offset 0x4D4).
    ("whale stage overlay", 0x800EE970, 0x800FF000, 23787, 0),
]


def addr_to_disc(addr: int, region_name: str) -> int:
    """PS1 RAM address -> raw .bin byte offset (single byte; callers iterate)."""
    for name, lo, hi, sec0, off0 in REGIONS:
        if name == region_name and lo <= addr < hi:
            delta = addr - lo + off0
            sec = sec0 + delta // USER_LEN
            return sec * SECTOR_RAW + USER_OFF + delta % USER_LEN
    raise ValueError(f"no region {region_name!r} maps RAM 0x{addr:08X}")


# ---- AP basepatch edit list -------------------------------------------------
# NOTE: do NOT suppress the results-overlay weapon commit (0x800EECCC): story
# chapters advance on popcount(0x800D1C4C) - killing the commit softlocks the
# endgame. 0x1C4C stays the game-written kill record; randomization decouples
# the CAPABILITY readers instead.
#
# Weapon capability decoupling: the three stage-load repopulation sites read
# save weapons 0x1C4C into the live player struct. Changing each lbu's offset
# byte 0x4C -> 0x4D derives capability from 0x800D1C4D (unused save byte,
# memory-card-persisted) = the AP-owned weapons byte the client writes.
# Pickup check-record stub (patch spec item 2, proto v3): one shared stub in
# EXE free space serves every randomized pickup kind - the dispatcher enters
# handlers via `lw a0,table[kind]; jr a0` with s1 = the item object, so the
# stub reads kind (s1+0x82) and id (s1+2) itself. It appends
# {stage 0x800D1C0C, kind, id, seq} to the mailbox ring (16 slots at
# 0x801FA020, monotonic count u32 at 0x801FA080, seq bit7 = record valid) and
# exits through the consume-only tail j 0x800543C8 (li v0,3 = item consumed,
# no vanilla effect - the client owns all grants; the item respawns until the
# server confirms the check, which the client then acks by zeroing seq).
PICKUP_STUB_ADDR = 0x800776A0          # free-space run A (zero in file, canaried)
# v7: R3000 LOAD-DELAY-SLOT SAFE. A loaded value is not available to the
# very next instruction on the PS1 CPU; the v3..v6 stubs did lbu/sb pairs
# back-to-back and recorded every field one store late (live-diagnosed via
# the s1 capture). Loads now interleave through t4/t5/t6 with their first
# uses at least one instruction away - same layout the game's own compiled
# code achieves with explicit NOPs (see the dispatcher's lbu; nop; sltiu).
PICKUP_STUB = bytes.fromhex(
    "1f80083c"  # lui   t0, 0x801F
    "00a00835"  # ori   t0, t0, 0xA000     ; t0 = mailbox 0x801FA000
    "8000098d"  # lw    t1, 0x80(t0)       ; t1 = monotonic pickup count
    "0d800b3c"  # lui   t3, 0x800D         ; (fills t1's load delay slot)
    "0f002a31"  # andi  t2, t1, 0xF        ; ring slot index
    "80500a00"  # sll   t2, t2, 2
    "21500a01"  # addu  t2, t0, t2         ; t2 = mailbox + slot*4
    "0c1c6c91"  # lbu   t4, 0x1C0C(t3)     ; stage id (spawn engine's input)
    "82002d92"  # lbu   t5, 0x82(s1)       ; item kind (fills t4's delay)
    "02002e92"  # lbu   t6, 0x02(s1)       ; item id   (fills t5's delay)
    "20004ca1"  # sb    t4, 0x20(t2)       ; slot+0: stage
    "21004da1"  # sb    t5, 0x21(t2)       ; slot+1: kind
    "22004ea1"  # sb    t6, 0x22(t2)       ; slot+2: id
    "7f002c31"  # andi  t4, t1, 0x7F
    "80008c35"  # ori   t4, t4, 0x80       ; seq = (count & 0x7F) | 0x80
    "23004ca1"  # sb    t4, 0x23(t2)       ; slot+3: seq
    # Since disc rev 11: the debug s1-capture (`sw s1,0xA0(t2)`) that sat
    # here is STRIPPED. (Current disc revision is 12 - the tank fix.)
    # It mirrored the item object pointer into 0x801FA0A0+slot*4 solely so the
    # research Lua could dump object headers; nothing in the client read it,
    # and the capsule stub never wrote it - which is why capsule records
    # logged "captured s1 = 00000000". Stub is now 19 words / 76 bytes and its
    # tail sits at +0x48 instead of +0x4C.
    "01002925"  # addiu t1, t1, 1
    "f2500108"  # j     0x800543C8         ; consume item, no vanilla effect
    "800009ad"  # sw    t1, 0x80(t0)       ; (delay slot) commit count
)
RANDOMIZED_KINDS = (0x0, 0x1, 0x9, 0xA, 0xB)  # heart, EX, sub/W/EX-tank

# Armor-capsule check-record stub (patch spec item 6, proto v9). The capsule
# grant fn (static EXE, s1 = capsule object, id at s1+2) splits at 0x80055D60:
# id 8 (Zero-space Ultimate/Black-Zero capsule, not a location) keeps its
# vanilla path; ids 0-7 reach the parts RMW `lbu/or/sb 0xA1(a1)` at
# 0x80055DB8-DC8 and rejoin at 0x80055DCC (state advance + epilogue, all
# t-regs dead). The hook replaces the RMW head with `j stub; nop`; the stub
# appends {stage, kind 0x20 (synthetic - real dispatcher kinds stop well
# below), id, seq} to the same mailbox ring and rejoins - grant suppressed,
# capsule dialog untouched. Suppressed capsules re-record on revisit; the
# client de-dupes and maps stage -> capsule location.
CAPSULE_STUB_ADDR = 0x80077700         # free-space run A, after the pickup stub
CAPSULE_STUB = bytes.fromhex(
    "1f80083c"  # lui   t0, 0x801F
    "00a00835"  # ori   t0, t0, 0xA000     ; t0 = mailbox 0x801FA000
    "8000098d"  # lw    t1, 0x80(t0)       ; t1 = monotonic pickup count
    "0d800b3c"  # lui   t3, 0x800D         ; (fills t1's load delay slot)
    "0f002a31"  # andi  t2, t1, 0xF        ; ring slot index
    "80500a00"  # sll   t2, t2, 2
    "21500a01"  # addu  t2, t0, t2         ; t2 = mailbox + slot*4
    "0c1c6c91"  # lbu   t4, 0x1C0C(t3)     ; stage id (spawn engine's input)
    "02002e92"  # lbu   t6, 0x02(s1)       ; capsule id (fills t4's delay)
    "20000d24"  # addiu t5, zero, 0x20     ; kind 0x20 (ALU, fills t6's delay)
    "20004ca1"  # sb    t4, 0x20(t2)       ; slot+0: stage
    "21004da1"  # sb    t5, 0x21(t2)       ; slot+1: kind
    "22004ea1"  # sb    t6, 0x22(t2)       ; slot+2: id
    "7f002c31"  # andi  t4, t1, 0x7F
    "80008c35"  # ori   t4, t4, 0x80       ; seq = (count & 0x7F) | 0x80
    "23004ca1"  # sb    t4, 0x23(t2)       ; slot+3: seq
    "01002925"  # addiu t1, t1, 1
    "73570108"  # j     0x80055DCC         ; rejoin: state advance + return
    "800009ad"  # sw    t1, 0x80(t0)       ; (delay slot) commit count
)

# ---- Pickupsanity (PER-SEED, option-gated - deliberately NOT a base edit) ---
# Consumable pickups (kinds 0x02-0x08: small/large/full HP, weapon energy x3,
# 1-UP) become checks. Design mirrors the proven kind-0/1/9/A/B flow but is
# fully isolated from it: its own stub, its own ring, applied only when the
# option is on, so seeds without pickupsanity run byte-identical discs to
# v0.2.0 and none of the live-validated base behavior is touched.
#
# Identity: consumable ids are TYPE ids and collide (three Izzy capsules are
# all id 0x24), so the stub also records the placement-record pointer the
# spawner stored at obj+0x10 (sw $s2,0x10($s1) @ 0x8002B2B8). List bases are
# static EXE data, so the pointer uniquely names the pickup on every disc -
# the client resolves it via pickups.RECORD_TO_LOCATION.
#
# Ring 2 layout (plain RAM, no overlap with the 16x4B ring at 0x801FA020/
# count 0x801FA080): 32 slots x 8 bytes at 0x801FA100..0x801FA1FF =
# {stage u8, kind u8, id u8, seq u8, record_ptr u32}, monotonic count u32 at
# 0x801FA200. seq bit7 = record valid; client acks by zeroing seq. 32 held
# (un-acked) records before overwrite - an entire stage's consumables fit.
#
# Consumables have NO ownership test (init table 0x80011038 gives kinds
# 0x00-0x08 the shared generic init 0x80053858), so the tank-style
# already-owned despawn cannot occur; the vanilla respawn-on-revisit is what
# makes "record until server confirms, then ack" safe here too.
PICKUPSANITY_STUB_ADDR = 0x80077760    # free-space run A after the capsule
                                       # stub. The vanilla EXE holds 600
                                       # contiguous zero bytes from
                                       # 0x800776A0 to 0x800778F8, i.e. 102
                                       # free words from here (measured
                                       # 2026-08-09 off the disc; the older
                                       # "...-0x800777FF" note was cautious,
                                       # not the actual extent). This stub
                                       # uses 52.
#
# v2 (2026-08-09) - THE STUB NO LONGER EATS EVERY CONSUMABLE.
#
# Tester report: with pickupsanity on, health dropped by enemies did nothing
# until every pickup in the stage was checked. Cause: the collect dispatcher
# at 0x80054084 indexes by ITEM KIND, and kinds 0x02-0x08 are the same whether
# an item was placed in the stage or dropped by an enemy. The v1 stub ended in
# an unconditional `j 0x800543C8` (consume, no effect), so it ate the lot.
# `_pickup_dispatch_apply` restoring the vanilla handlers once a stage was
# fully checked is what made drops start working "later".
#
# The fix: work out whether the collected object is a spawner-PLACED pickup
# and, if not, hand it to the real vanilla handler for its kind.
#
# WHY obj+0x10 IS A SOUND TEST. The object allocator 0x8002C938 zeroes 156
# (0x9C) bytes of the pool slot on every allocation (`sb zero,(v0)` loop at
# 0x8002C97C, counter 0x9B..-1), and obj+0x10 is inside that wipe. The ONLY
# writer of a record pointer there is the placement spawner
# (`sw s2,0x10(s1)` @ 0x8002B2B8). So a dropped item carries 0, and no stale
# pointer can survive in a recycled slot - which was the one thing that could
# have made this approach silently useless.
#
# The minor/id checks are defence in depth on top of that, using facts the
# static extraction already proved (pickups.py): a placement record is
# {flags, minor, id, sub, s16 x, s16 y} with minor 0x2F = item, and the ctor
# at 0x8005367C maps id 0x20->kind 0x02 ... id 0x26->kind 0x08, i.e.
# id == kind + 0x1E. Verified to accept all 32 real records (test_disc.py).
#
# Falling through to a vanilla handler is register-safe: 0x80054164/98/D8,
# 0x80054204 and 0x80054218 read only s0 and s1 and rebuild v0/v1/a0/a1
# themselves - none of them read the t-registers this stub uses as scratch.
#
# R3000 LOAD-DELAY-SLOT SAFE (the v3..v6 lesson): every load's value is first
# used at least 2 instructions later - audit in the word comments, and
# machine-checked in test_disc.py along with every branch target.
PICKUPSANITY_STUB = bytes.fromhex(
    "10002f8e"  # lw $t7, 0x10($s1)                 ; record ptr - 0 unless spawner-placed
    "82002d92"  # lbu $t5, 0x82($s1)                ; item kind (fills t7's delay)
    "00000000"  # nop
    "2600e011"  # beqz $t7, 0x80077808              ; no record => enemy drop, go vanilla
    "00000000"  # nop
    "0100ee91"  # lbu $t6, 1($t7)                   ; record minor
    "2f001824"  # addiu $t8, $zero, 0x2f
    "2200d815"  # bne $t6, $t8, 0x80077808          ; minor != 0x2F => not an item record
    "00000000"  # nop
    "0200ee91"  # lbu $t6, 2($t7)                   ; record id
    "1e00b825"  # addiu $t8, $t5, 0x1e              ; expected id = kind + 0x1E
    "1e00d815"  # bne $t6, $t8, 0x80077808          ; mismatch => stale/foreign record
    "00000000"  # nop
    "0780183c"  # lui $t8, 0x8007                   ; CHECKED_TABLE
    "58781827"  # addiu $t8, $t8, 0x7858
    "0000198f"  # lw $t9, ($t8)                     ; SCAN: next checked record ptr
    "00000000"  # nop
    "05002013"  # beqz $t9, 0x800777bc              ; terminator => nothing matched => record it
    "04001827"  # addiu $t8, $t8, 4                 ; (delay) advance
    "fbff2f17"  # bne $t9, $t7, 0x8007779c          ; no match => keep scanning
    "00000000"  # nop
    "02de0108"  # j 0x80077808                      ; MATCH => already checked => let it heal
    "00000000"  # nop
    "1f80083c"  # lui $t0, 0x801f                   ; RECORD:
    "00a10835"  # ori $t0, $t0, 0xa100              ; t0 = ring2 base 0x801FA100
    "0001098d"  # lw $t1, 0x100($t0)                ; t1 = monotonic count
    "0d800b3c"  # lui $t3, 0x800d                   ; (fills t1's delay)
    "1f002a31"  # andi $t2, $t1, 0x1f               ; ring slot index (32 slots)
    "c0500a00"  # sll $t2, $t2, 3                   ; *8 bytes
    "21500a01"  # addu $t2, $t0, $t2                ; t2 = slot address
    "0c1c6c91"  # lbu $t4, 0x1c0c($t3)              ; stage id
    "02002e92"  # lbu $t6, 2($s1)                   ; item id (fills t4's delay)
    "00004ca1"  # sb $t4, ($t2)                     ; slot+0: stage
    "01004da1"  # sb $t5, 1($t2)                    ; slot+1: kind
    "02004ea1"  # sb $t6, 2($t2)                    ; slot+2: id
    "04004fad"  # sw $t7, 4($t2)                    ; slot+4: record ptr
    "7f002c31"  # andi $t4, $t1, 0x7f
    "80008c35"  # ori $t4, $t4, 0x80                ; seq = (count & 0x7F) | 0x80
    "03004ca1"  # sb $t4, 3($t2)                    ; slot+3: seq
    "01002925"  # addiu $t1, $t1, 1
    "f2500108"  # j 0x800543c8                      ; consume, no vanilla effect
    "000109ad"  # sw $t1, 0x100($t0)                ; (delay) commit count
    "feffae25"  # addiu $t6, $t5, -2                ; VANILLA: kind - 2
    "0700d82d"  # sltiu $t8, $t6, 7                 ; kinds 0x02..0x08 only
    "08000013"  # beqz $t8, 0x80077834              ; out of range: consume as before
    "80700e00"  # sll $t6, $t6, 2                   ; (delay) *4
    "0780183c"  # lui $t8, 0x8007
    "3c781827"  # addiu $t8, $t8, 0x783c            ; t8 = handler jump table
    "21c00e03"  # addu $t8, $t8, $t6
    "0000198f"  # lw $t9, ($t8)                     ; handler address
    "00000000"  # nop                               ; (t9 load delay)
    "08002003"  # jr $t9                            ; enter it with s0/s1 untouched
    "00000000"  # nop
    "f2500108"  # j 0x800543c8                      ; CONSUME:
    "00000000"  # nop
    # ---- vanilla handler jump table, one word per kind 0x02..0x08 ----
    "64410580"  # 0x80054164  kind 0x02  small HP
    "98410580"  # 0x80054198  kind 0x03  large HP
    "d8410580"  # 0x800541d8  kind 0x04  full HP
    "04420580"  # 0x80054204  kind 0x05  small weapon
    "04420580"  # 0x80054204  kind 0x06  large weapon (shared)
    "04420580"  # 0x80054204  kind 0x07  full weapon (shared)
    "18420580"  # 0x80054218  kind 0x08  1-UP
    # ---- CHECKED_TABLE @0x80077858: 12 slots + terminator,
    # written by the client every poll it changes. Zeroed here so a disc
    # with no client attached behaves exactly like v2.
    "00000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000"
)
# Where the jump table lands inside the stub, and what it must contain. Kept
# next to the blob so the test can check both without re-deriving them.
PICKUPSANITY_VANILLA_TABLE_ADDR = 0x8007783C
# The v3 CHECKED_TABLE: record pointers the client considers already checked,
# zero-terminated. The stub walks it and hands any match to the vanilla
# handler instead of recording it, so a stage can heal SOME capsules while
# still recording the others - which the kind-indexed dispatch table can never
# express. That granularity is what both the re-collect complaint and the
# multiworld-collect one needed (a collect marks locations checked in YOUR
# world without you ever touching them, and those capsules were then eaten
# with no heal and no check).
PICKUPSANITY_CHECKED_TABLE_ADDR = 0x80077858
PICKUPSANITY_CHECKED_SLOTS = 12        # deepest stage holds 8
VANILLA_DISPATCH = {
    0x2: 0x80054164,   # small HP
    0x3: 0x80054198,   # large HP
    0x4: 0x800541D8,   # full HP
    0x5: 0x80054204,   # small weapon
    0x6: 0x80054204,   # large weapon  (same handler)
    0x7: 0x80054204,   # full weapon   (same handler)
    0x8: 0x80054218,   # 1-UP
}
DISPATCH_TABLE_ADDR = 0x80011068       # collect jump table, one word per kind
CONSUMABLE_KINDS = (0x2, 0x3, 0x4, 0x5, 0x6, 0x7, 0x8)


def pickupsanity_edits() -> list[tuple[int, bytes, str]]:
    """Per-seed edit rows for Rom.patch_rom when the option is on."""
    return [(PICKUPSANITY_STUB_ADDR, PICKUPSANITY_STUB, "SLUS exe")] + [
        (DISPATCH_TABLE_ADDR + kind * 4,
         PICKUPSANITY_STUB_ADDR.to_bytes(4, "little"), "SLUS exe")
        for kind in CONSUMABLE_KINDS
    ]


BASE_EDITS: list[tuple[int, bytes, str]] = [
    (0x8003C324, b"\x4D", "SLUS exe"),
    (0x8003D660, b"\x4D", "SLUS exe"),
    (0x8003D814, b"\x4D", "SLUS exe"),
    (PICKUP_STUB_ADDR, PICKUP_STUB, "SLUS exe"),
] + [
    # Jump-table redirects for the randomized kinds. Base-patch for now;
    # becomes per-seed edits once options can keep kinds vanilla.
    (0x80011068 + kind * 4, PICKUP_STUB_ADDR.to_bytes(4, "little"), "SLUS exe")
    for kind in RANDOMIZED_KINDS
] + [
    # Armor-capsule hook (spec item 6): stub, grant-RMW-head redirect, and
    # the spawn-gate retarget (id!=8 branch at 0x80055018 jumps past the
    # despawn ladder to its JOIN 0x80055130, where a3=0 from the prologue
    # takes the spawn branch) so an AP-GRANTED armor part can never despawn
    # an unchecked capsule (missable-check hazard). NOT 0x80055148 directly
    # (the v10 fix for the v9 area-entry freeze): the join beq's delay slot
    # `addiu a0,zero,0x86` feeds the spawn path's jal at 0x8005518C -
    # skipping it passes the capsule object pointer as a0 and the game
    # hangs when the capsule spawns.
    (CAPSULE_STUB_ADDR, CAPSULE_STUB, "SLUS exe"),
    (0x80055DB8, bytes.fromhex("c0dd010800000000"), "SLUS exe"),  # j stub; nop
    (0x80055018, bytes.fromhex("4500c214"), "SLUS exe"),          # bne -> join
] + [
    # Tank already-owned despawn (disasm + live capture 2026-08-03). The item
    # init 0x800535C8 tests "do I already own this?" per kind and, when the
    # answer is yes, writes 3 to obj+0x04 which destroys the object one frame
    # after construction. The AP client grants tanks by setting exactly those
    # ownership bits (that is what shows a tank in the pause menu), so a tank
    # arriving from the multiworld DELETED the pickup that is its own check -
    # permanently, and those locations can hold progression.
    # Measured in Grizzly Slash, one pass: consumable object lived 251
    # frames, an un-owned Heart Tank 47, the OWNED Sub-Tank exactly 2.
    # Zeroing the three per-kind masks defeats the test for tanks only;
    # hearts (kind 0), EX items (kind 1) and consumables are untouched, and
    # hearts never needed it because the client grants those via max HP.
    # The client reads TANK_FIX_PROBE_ADDR to tell a fixed disc from an old
    # one and only applies its own workaround when this patch is absent.
    (0x80053804, (0x24020000).to_bytes(4, "little"), "SLUS exe"),  # sub-tanks
    (0x80053838, (0x30420000).to_bytes(4, "little"), "SLUS exe"),  # W-Tank
    (0x80053848, (0x30420000).to_bytes(4, "little"), "SLUS exe"),  # EX-Tank
] + [
    # Launch determinism, ENIGMA ONLY (research overlay-findings 11): the
    # resolution roll `andi v1,v0,0xF` -> `li v1,0`; success <=> score > 0,
    # and the
    # client owns the score bytes (pinned each cycle from AP part items).
    # Never ship this word without the client's score pinning.
    # The shuttle's two rolls are per-seed edits (Rom.SHUTTLE_CERTAIN), so this
    # list still reproduces the v12 disc that was validated in play.
    (0x800FA0D4, (0x24030000).to_bytes(4, "little"), "launch overlay"),
]


# ---- Stage music shuffle -----------------------------------------------------
# All music is CD-XA streamed out of XA/BGM.XA. Two EXE tables sit between the
# game and the audio:
#
#   STREAM TABLE  0x800705DC, 31 x 16 bytes {start, end, channel, loop}
#                 -> where a BGM id lives on the disc
#   CUE TABLE     0x800707CC, 8 bytes per stage id, four (id, volume) pairs
#                 -> which BGM id a stage asks for
#
# `play_bgm(id, volume)` (0x800177B0) is the stream table's only reader;
# `bgm_for_current_stage()` (0x80017B84) indexes the cue table with the stage
# id at 0x800D1C0C - the spawn engine's stage input, per the RAM notes.
#
# WE EDIT THE CUE TABLE, NEVER THE STREAM TABLE. Permuting the stream table
# would move a track for every context that plays it; rewriting cue rows moves
# it only for the stages we name, so the hub, cutscenes, the transition screen
# and every jingle keep vanilla music by construction, with nothing to exclude
# by hand. Confirmed live 2026-09-06 on both games: two stages traded themes
# and an untouched third stayed vanilla
# (ai-docs/plans/2026-09-06_music-randomization-feasibility.md).
#
# Rows are chosen from what the research docs actually pin down. EXCLUDED:
#   0x0B        the Enigma/shuttle LAUNCH CUTSCENE - overlay-findings records
#               that confirming a launch sets mode 0x14 (story cutscene) and
#               stage id 0x0B. It looks exactly like a stage in this table and
#               is not one.
#   0x0D, 0x0E  unidentified, and cutscene-shaped: 0x0D mixes in id 0x18,
#               an 8-second one-shot no stage would use
#   0x0F        the ram-notes call it the transition screen outright
#   0x17..0x1C  the hub / menu block
# INCLUDED: 0x09 and 0x0A are the Enigma and shuttle Dynamo sorties (they share
# one track); 0x10..0x15 are the Zero Space set, of which 0x10/0x11/0x12 are
# confirmed Zero Space 1, Zero Space 2 and the X-vs-Zero duel. 0x13..0x15 are
# unlabelled but carry the SAME track as those three, so they can only ever
# move with them - excluding them would make the set disagree with itself.
MUSIC_CUE_TABLE = 0x800707CC
MUSIC_REGION = "SLUS exe"

# Vanilla row bytes, extracted from the disc EXE rather than transcribed.
# Each row is four (id, volume) pairs; only the id bytes are ever rewritten -
# the volumes are the game's own mix (0x70/0x75/0x78/0x7F) and are left alone.
MUSIC_STAGE_ROWS: dict[int, bytes] = {
    0x00: bytes.fromhex("0275037002750370"),   # Intro stage
    0x01: bytes.fromhex("047f047f047f047f"),   # Grizzly Slash
    0x02: bytes.fromhex("0b7f0b7f0b7f0b7f"),   # Dark Dizzy
    0x03: bytes.fromhex("0575057505750575"),   # Duff McWhalen
    0x04: bytes.fromhex("0878087808780878"),   # Mattrex
    0x05: bytes.fromhex("0675067506750675"),   # Squid Adler
    0x06: bytes.fromhex("0a7f0a7f0a7f0a7f"),   # Izzy Glow
    0x07: bytes.fromhex("077f077f077f077f"),   # Axle the Red
    0x08: bytes.fromhex("097f097f097f097f"),   # The Skiver
    0x09: bytes.fromhex("0f7f0f7f0f7f0f7f"),   # Dynamo sortie (Enigma)
    0x0A: bytes.fromhex("0f7f0f7f0f7f0f7f"),   # Dynamo sortie (shuttle)
    0x0C: bytes.fromhex("0d7f0d7f0d7f0d7f"),   # Sigma
    0x10: bytes.fromhex("0c7f0c7f0c7f0c7f"),   # Zero Space 1
    0x11: bytes.fromhex("0c7f0c7f0c7f0c7f"),   # Zero Space 2
    0x12: bytes.fromhex("0c7f0c7f0c7f0c7f"),   # X vs Zero duel
    0x13: bytes.fromhex("0c7f0c7f0c7f0c7f"),   # Zero Space (unlabelled)
    0x14: bytes.fromhex("0c7f0c7f0c7f0c7f"),   # Zero Space (unlabelled)
    0x15: bytes.fromhex("0c7f0c7f0c7f0c7f"),   # Zero Space (unlabelled)
    0x16: bytes.fromhex("0275037002750370"),   # training
}

# Each of these rows is one or more PLACES. The row's four (id, volume) pairs
# are indexed d*2 + c, where d is the byte at 0x800D1C0D and c the byte at
# 0x800D1C44 - so d=0 is pairs {0,1} and c=0 is pairs {0,2}.
#
# The intro row is the one that matters here: 02/03/02/03 means C selects
# between two DIFFERENT tracks, a two-part theme. Pairs {0,2} are part A and
# {1,3} part B, and flattening the row to one track would lose that.
#
# A slot is a PLACE, and every slot's positions hold ONE track in vanilla.
# Music is assigned per slot, so places that merely happened to share a track
# no longer have to - the six Zero Space rows were one track in vanilla and
# Zero Space 1, Zero Space 2 and the duel now roll separately.
#
# Rows 0x13..0x15 are the exception, kept together as ONE slot deliberately.
# They carry the same track as the confirmed Zero Space rows but are
# unlabelled, so they may well be further ROOMS of a stage rather than stages
# of their own - and splitting a room off from its stage would change the
# music mid-visit. Splitting what is documented and leaving what is not is the
# conservative half of that trade.
MUSIC_SLOTS: tuple[tuple[str, tuple[tuple[int, tuple[int, ...]], ...]], ...] = (
    ("Intro (part A)",      ((0x00, (0, 2)), (0x16, (0, 2)))),
    ("Intro (part B)",      ((0x00, (1, 3)), (0x16, (1, 3)))),
    ("Grizzly Slash",       ((0x01, (0, 1, 2, 3)),)),
    ("Dark Dizzy",          ((0x02, (0, 1, 2, 3)),)),
    ("Duff McWhalen",       ((0x03, (0, 1, 2, 3)),)),
    ("Mattrex",             ((0x04, (0, 1, 2, 3)),)),
    ("Squid Adler",         ((0x05, (0, 1, 2, 3)),)),
    ("Izzy Glow",           ((0x06, (0, 1, 2, 3)),)),
    ("Axle the Red",        ((0x07, (0, 1, 2, 3)),)),
    ("The Skiver",          ((0x08, (0, 1, 2, 3)),)),
    ("Enigma sortie",       ((0x09, (0, 1, 2, 3)),)),
    ("Shuttle sortie",      ((0x0A, (0, 1, 2, 3)),)),
    ("Sigma",               ((0x0C, (0, 1, 2, 3)),)),
    ("Zero Space 1",        ((0x10, (0, 1, 2, 3)),)),
    ("Zero Space 2",        ((0x11, (0, 1, 2, 3)),)),
    ("X vs Zero duel",      ((0x12, (0, 1, 2, 3)),)),
    ("Zero Space (unidentified rooms)",
                            ((0x13, (0, 1, 2, 3)), (0x14, (0, 1, 2, 3)),
                             (0x15, (0, 1, 2, 3)))),
)

# The tracks those rows use - the pool, and nothing outside it. Every one is a
# full-length looping stream (307-364 s), so any of them can stand in for any
# other without a stage falling silent partway through.
MUSIC_STAGE_TRACKS: tuple[int, ...] = (
    0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D,
    0x0F)


def music_assignment(rng) -> dict[str, int]:
    """Roll a track for every slot.

    There are more PLACES than tracks (17 against 13), which is the price of
    splitting the shared ones - so this cannot be a permutation and some track
    has to appear twice. It deals a bag rather than sampling per slot: every
    track goes in once, then `r` further tracks are drawn WITHOUT replacement
    to fill the remainder. So each track is used at least once, none more than
    twice, and which ones repeat is uniform rather than falling on whichever
    slots happen to come last.

    Two constraints on top. Slots that SHARE A ROW are kept distinct -
    splitting the two halves of the intro is the whole point of having two
    slots for it, and a roll handing both the same track would quietly undo
    that. And no place keeps the track it already had, because this is
    cosmetic and a stage still playing its own theme reads as the option not
    working.
    """
    pool = list(MUSIC_STAGE_TRACKS)
    k, r = divmod(len(MUSIC_SLOTS), len(pool))
    for _attempt in range(50):
        bag = pool * k + rng.sample(pool, r)
        rng.shuffle(bag)
        out = {name: bag[i] for i, (name, _pos) in enumerate(MUSIC_SLOTS)}
        if not _shares_a_row_track(out) and not _keeps_its_own_track(out):
            return out
    return out          # 50 unlucky deals: take it rather than loop forever


def slot_vanilla_tracks() -> dict[str, int]:
    """What each slot plays in the unpatched game."""
    out = {}
    for name, positions in MUSIC_SLOTS:
        row, pairs = positions[0]
        out[name] = MUSIC_STAGE_ROWS[row][pairs[0] * 2]
    return out


def _keeps_its_own_track(assignment: dict[str, int]) -> bool:
    """True if any place drew the very track it already had.

    Worth rejecting: this is a COSMETIC option, so a stage that still plays
    its own theme is indistinguishable from the option not working. With 17
    places over 13 tracks that lands on roughly one stage per seed, which is
    often enough to be noticed and reported as a bug.
    """
    vanilla = slot_vanilla_tracks()
    return any(assignment[name] == vanilla[name] for name in vanilla)


def _shares_a_row_track(assignment: dict[str, int]) -> bool:
    """True if one cue row has two slots on the same track."""
    per_row: dict[int, list[int]] = {}
    for name, positions in MUSIC_SLOTS:
        for row, _pairs in positions:
            per_row.setdefault(row, []).append(assignment[name])
    return any(len(v) != len(set(v)) for v in per_row.values())


def music_edits(assignment: dict[str, int]) -> list[tuple[int, bytes, str]]:
    """Cue-row rewrites for a slot assignment, or nothing.

    EVERY stage row is emitted whenever the option is on, including rows no
    roll happened to change. Skipping them would make the edit SITES depend on
    the seed, and the unpatcher's manifest is built by running patch_rom once
    at a fixed seed: a row skipped in that build would have no vanilla bytes
    recorded, and a player whose seed DID move that row could not be
    unpatched. A handful of no-op byte writes is the cheap side of that trade.
    """
    if not assignment:
        return []
    names = {name for name, _pos in MUSIC_SLOTS}
    if set(assignment) != names:
        raise ValueError("music assignment must cover exactly the slots")
    unknown = set(assignment.values()) - set(MUSIC_STAGE_TRACKS)
    if unknown:
        raise ValueError(f"music assignment uses non-stage tracks: {unknown}")
    missing = set(MUSIC_STAGE_TRACKS) - set(assignment.values())
    if missing:
        raise ValueError(
            "music assignment drops "
            f"{sorted(hex(m) for m in missing)} - every stage theme must still "
            "be reachable somewhere")

    rows = {row: bytearray(vanilla)
            for row, vanilla in MUSIC_STAGE_ROWS.items()}
    for name, positions in MUSIC_SLOTS:
        track = assignment[name]
        for row, pairs in positions:
            for pair in pairs:
                rows[row][pair * 2] = track
    return [(MUSIC_CUE_TABLE + row * 8, bytes(rows[row]), MUSIC_REGION)
            for row in sorted(rows)]


# ---- The life bar's low end (PER-SEED, only when the seed can go under 32) ---
# The player life bar picks its frame as a SPRITE INDEX, `(maxHP - 32) / 2 +
# 0x88`, clamped only at the TOP (0x98). Two identical copies of the block:
#
#   80025D3C: lb    v0, 0x47(v1)      ; v1 = 0x800D1C00 + charIdx
#   80025D44: addiu v0, v0, -32       ; <- the site we patch
#   80025D48: srl   v1, v0, 31        ; the signed-rounding trio: for x >= 0 it
#   80025D4C: addu  v0, v0, v1        ;   is a no-op, so flooring first lets us
#   80025D50: sra   v0, v0, 1         ;   drop it and keep the same result
#   80025D54: addiu s3, v0, 136       ; <- where the hook returns
#   80025D58: slti  v1, s3, 153       ; the ONLY clamp, and it is the top one
#
# THERE IS NO LOWER CLAMP, so a maximum below 32 indexes beneath the bar
# artwork and draws other HUD sprites. This is the same defect X6 shipped and
# then fixed (MMX6 handoff 2026-09-04); X5's code is instruction-for-
# instruction identical, so the fix is X6's, with four addresses changed.
# Verified against `Games/MegamanX5/Megaman X5.bin` on 2026-09-06 by extracting
# the SLUS region and disassembling both sites - not inferred from X6.
#
# ABOVE 64 nothing changes. The frame stops growing while the fill keeps going,
# so a large maximum draws a bar that overflows its own container. That is how
# the genre draws a bar past its vanilla maximum, it is what X6's players read
# as correct, and it is Ivor's explicit call for X5 (2026-09-06). Do not
# "fix" it by capping the value - X6 did exactly that and reverted it a day
# later, having closed the half that was never broken.
#
# The floor cannot be done in place: it needs four operations (sra/nor/and to
# clamp at zero, then the shift) where the rounding trio needs three - one
# instruction over, at both sites. So each site jumps to a six-word hook.
LIFE_BAR_REGION = "SLUS exe"
LIFE_BAR_VANILLA_SUB = 0x2442FFE0      # addiu v0, v0, -32, the word each has
# Free-space run A, after the pickupsanity checked table (which ends by
# 0x8007788C). The run is 0x800776A0..0x800778F8; two hooks need 48 bytes and
# leave ~56 spare. Same validated run the pickup/capsule/pickupsanity stubs
# already live in, deliberately - it is zero in the file AND canaried at
# runtime, which a merely-zero region elsewhere in the EXE is not.
LIFE_BAR_HOOK_ADDR = 0x80077890
LIFE_BAR_RUN_END = 0x800778F8          # first byte past free-space run A

# (label, site patched with the jump, address the hook returns to)
LIFE_BAR_SITES: list[tuple[str, int, int]] = [
    ("life bar frame (player HUD)", 0x80025D44, 0x80025D54),
    ("life bar frame (second copy)", 0x80026030, 0x80026040),
]

_LIFE_BAR_BODY: tuple[int | None, ...] = (
    0x2442FFE0,     # addiu v0, v0, -32     x = maxHP - 32
    0x00021FC3,     # sra   v1, v0, 31      -1 if x < 0 else 0
    0x00601827,     # nor   v1, v1, zero    0 if x < 0 else -1
    0x00431024,     # and   v0, v0, v1      max(x, 0)   <- the floor
    None,           # j     <return>        filled in per site
    0x00021043,     # sra   v0, v0, 1       DELAY SLOT: the /2
)
LIFE_BAR_HOOK_WORDS = len(_LIFE_BAR_BODY)


def _life_bar_jump(target: int) -> int:
    """`j target` as a whole instruction word."""
    return (0x02 << 26) | ((target >> 2) & 0x03FFFFFF)


def life_bar_edits(starting_hp: int) -> list[tuple[int, bytes, str]]:
    """Floor the life bar's frame index at 0x88, or nothing.

    Emitted ONLY when the seed can actually go below 32. Max HP is
    `starting_hp` plus upgrades, and nothing in X5 ever takes life away, so a
    seed starting at 32 or above can never reach the broken range - and gets a
    byte-identical disc.

    The outgoing jump's delay slot is vanilla's `srl v1, v0, 31`, which writes
    only v1; the hook recomputes v1 from v0 (still the raw maximum), so the
    leaked instruction is harmless. The return jump's delay slot does the
    shift, so no slot is wasted.
    """
    if starting_hp >= 32:
        return []
    out: list[tuple[int, bytes, str]] = []
    hook = LIFE_BAR_HOOK_ADDR
    for _label, site, ret in LIFE_BAR_SITES:
        out.append((site, _life_bar_jump(hook).to_bytes(4, "little"),
                    LIFE_BAR_REGION))
        body = b"".join(
            (_life_bar_jump(ret) if word is None else word).to_bytes(4, "little")
            for word in _LIFE_BAR_BODY)
        out.append((hook, body, LIFE_BAR_REGION))
        hook += len(body)
    if hook > LIFE_BAR_RUN_END:
        raise ValueError(
            f"life bar hooks run past free-space run A "
            f"(0x{hook:08X} > 0x{LIFE_BAR_RUN_END:08X})")
    return out


# ---- Mode2 Form1 EDC/ECC (Corlett ecm-style tables) --------------------------
_ecc_f = [0] * 256
_ecc_b = [0] * 256
_edc = [0] * 256
for _i in range(256):
    _j = ((_i << 1) ^ (0x11D if (_i & 0x80) else 0)) & 0xFF
    _ecc_f[_i] = _j
    _ecc_b[_i ^ _j] = _i
    _e = _i
    for _ in range(8):
        _e = (_e >> 1) ^ (0xD8018001 if (_e & 1) else 0)
    _edc[_i] = _e


def _edc_compute(data: bytes) -> int:
    edc = 0
    for b in data:
        edc = (edc >> 8) ^ _edc[(edc ^ b) & 0xFF]
    return edc


def _ecc_block(sec: bytearray, major_count: int, minor_count: int,
               major_mult: int, minor_inc: int, dest: int) -> None:
    size = major_count * minor_count
    for major in range(major_count):
        index = (major >> 1) * major_mult + (major & 1)
        ecc_a = 0
        ecc_b = 0
        for _ in range(minor_count):
            temp = 0 if index < 4 else sec[0xC + index]  # header zeroed (Mode 2)
            index += minor_inc
            if index >= size:
                index -= size
            ecc_a ^= temp
            ecc_b ^= temp
            ecc_a = _ecc_f[ecc_a]
        ecc_a = _ecc_b[_ecc_f[ecc_a] ^ ecc_b]
        sec[dest + major] = ecc_a
        sec[dest + major + major_count] = ecc_a ^ ecc_b


def regenerate_sector(image: bytearray, sector: int) -> None:
    base = sector * SECTOR_RAW
    sec = bytearray(image[base:base + SECTOR_RAW])
    if sec[15] != 2 or (sec[18] & 0x20):
        raise ValueError(f"sector {sector} is not Mode2 Form1")
    edc = _edc_compute(bytes(sec[0x10:0x818]))
    sec[0x818:0x81C] = edc.to_bytes(4, "little")
    _ecc_block(sec, 86, 24, 2, 86, 0x81C)    # P parity
    _ecc_block(sec, 52, 43, 86, 88, 0x8C8)   # Q parity
    image[base:base + SECTOR_RAW] = sec


def apply_basepatch(rom: bytes, extra_edits: Iterable[tuple[int, bytes, str]] = ()) -> bytes:
    """Apply BASE_EDITS (+ per-seed extras), then regenerate EDC/ECC for every
    touched sector. The single funnel for all image modification."""
    image = bytearray(rom)
    touched: dict[int, None] = {}
    for addr, payload, region in list(BASE_EDITS) + list(extra_edits):
        for i, b in enumerate(payload):
            off = addr_to_disc(addr + i, region)
            image[off] = b
            touched[off // SECTOR_RAW] = None
    for sector in sorted(touched):
        regenerate_sector(image, sector)
    return bytes(image)
