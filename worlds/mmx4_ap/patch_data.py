"""The assembled disc patch. GENERATED - do not edit.

Written by Scripts/mmx4_export.py in the mmx4-ap-research repo, which holds the
commented source of every hook (Scripts/mmx4_hooks.py).
"""

# (label, RAM address, vanilla bytes, new bytes)
BASE_EDITS = [
    ('live weapons read the AP byte, not the kill record', 0x8003525C,
     "19228490",
     "21228490"),
    ('Heart Tank no longer grows max HP', 0x800C0248,
     "062223a0",
     "00000000"),
    ('Sub Tank touch: test the record', 0x800C0264,
     "0000a494",
     "0800a494"),
    ('Sub Tank touch: write the record', 0x800C0294,
     "0000a2a4",
     "0800a2a4"),
    ('Weapon Tank touch: test the record', 0x800C02E8,
     "00000795",
     "08000795"),
    ('Weapon Tank touch: write the record', 0x800C0324,
     "000002a5",
     "080002a5"),
    ('EX Tank touch: test the record', 0x800C034C,
     "00000795",
     "08000795"),
    ('EX Tank touch: write the record', 0x800C0388,
     "000002a5",
     "080002a5"),
    ('Sub Tank spawn: test the record', 0x800BF948,
     "1a22a594",
     "2222a594"),
    ('Weapon Tank spawn: test the record', 0x800BF96C,
     "1a22a594",
     "2222a594"),
    ('EX Tank spawn: test the record', 0x800BF990,
     "1a22a594",
     "2222a594"),
    ('loose pickups: ask our touch test', 0x800C00FC,
     "58b0000c",
     "58b9030c"),
    ('capsule: wait step', 0x8010D3E0,
     "0c670c80",
     "f0e50e80"),
    ('stage select: confirm', 0x8002EC88,
     "1680023c0c6c4294",
     "adb9030800000000"),
    ('capsule: spawn test', 0x800C63E8,
     "080040101400b1af",
     "a0b903081400b1af"),
    ('capsule: record instead of granting armor', 0x800C7084,
     "1780023cf721428000000000080040100f0002241480013c6f1922a0",
     "020002820f80013c2108220001000224380c22a04f1c030800000000"),
]

# group -> the edits it switches on
OPTION_EDITS = {
    'text_skip': [
        ('dialogue boxes fill at once', 0x80022E14,
         "02004010",
         "00000000"),
        ('dialogue boxes advance by themselves', 0x80022E50,
         "07014010",
         "00000000"),
    ],
    'skip_intro_videos': [
        ('no opening movie', 0x8001D258,
         "0060000c",
         "00000000"),
        ('the title screen never times out into a demo', 0x8001E650,
         "ffff4224",
         "00004224"),
    ],
    'exit_stage_anytime': [
        ('Exit is offered whether or not the Maverick is beaten', 0x8002FF64,
         "03004010",
         "00000000"),
    ],
    'stage_unlocks': [
        ('stage select greys locked stages (address, high half)', 0x8002E5EC,
         "1780093c",
         "0f80093c"),
        ('stage select greys locked stages (address, low half)', 0x8002E5F0,
         "19222991",
         "320c2991"),
    ],
    'life_bars': [
        ('life bars: length', 0x80025414,
         "5c00029200000000",
         "d7b9030800000000"),
        ('life bars: frame', 0x80024ECC,
         "e0ffa524c2170500",
         "fdb9030800000000"),
        ('giga gauge is capped as an unsigned number', 0x800BFFD4,
         "31004228",
         "3100422c"),
    ],
    'boss_lookups': [
        ('boss pattern lookup: spider_move', 0x80065268,
         "5c00829000000000",
         "08ba030800000000"),
        ('boss pattern lookup: spider_wait', 0x8006529C,
         "5c00829000000000",
         "10ba030800000000"),
        ('boss pattern lookup: stingray', 0x800703F8,
         "5c00228200000000",
         "18ba030800000000"),
        ('boss pattern lookup: walrus', 0x800742C4,
         "5c00228200000000",
         "20ba030800000000"),
        ('boss pattern lookup: owl', 0x800785FC,
         "5c00228200000000",
         "28ba030800000000"),
        ('boss pattern lookup: colonel', 0x80088A44,
         "5c000382abaa4234",
         "30ba0308abaa4234"),
    ],
    'boss_attack': [
        ('boss damage: contact and shots', 0x8002DBA8,
         "6000249200000000",
         "38ba030c60002492"),
        ('boss damage: grabs', 0x80036470,
         "ffff02241480013c",
         "58ba030800000000"),
    ],
    'archive_id': [
        ('note the player archive', 0x80012EF0,
         "b64e000c",
         "5fba030c"),
    ],
    'secret_armor': [
        ('reload the player archive for a stage', 0x8001FBEC,
         "054c000c",
         "62ba030c"),
    ],
    'recolor': [
        ('repaint the player', 0x80012F2C,
         "0457000c",
         "78ba030c"),
    ],
}

# The hooks, in the game's dead developer path table.
HOOK_ADDR = 0x800EE560
HOOK_CODE = (
    "e8ffbd271400bfaf58b0000c000000001b0040101000088e0f80093c17000011"
    "a00c2925ffff08312150000000002b95020029251100601100000000fbff6815"
    "01004a250f800c3c21608a013f0c8d9101000e240900a01503000d246f0c8ea1"
    "04000da221200000150005240355000c21300000020000102110000001000224"
    "1400bf8f1800bd270800e003000000001780083c0322098114800a3c03002015"
    "00000000c319030800000000d2184b850a008c84d6184d850e008e8423586c01"
    "14006b2529006b2d130060112368ae016800ad257900ad2d0f00a01102008c80"
    "0f80083c21400c0101000924380c09a10a000924050089a0e8ffbd271400bfaf"
    "21200000150005240355000c213000001400bf8f1800bd270800e00300000000"
    "020003820f80023c21104300380c4590060060141780023cdd21428005000324"
    "0200431000000000010005241f190308000000001680023c0c6c42940f80083c"
    "000143300e00601003000a24310c099117800b3c0a002a150000000008226991"
    "2120000003002939082269a1150005240355000c213000001680023c0c6c4294"
    "00000000400842301000401003000382080002240f0062100f80083c21400301"
    "4c4709910f80083c300c0a91ffff292506502a0101004a310600401521200000"
    "060005240355000c213000005bbb0008000000002abb0008000000005c000892"
    "300003240500a0147f0015311780093c062229910c0000100000000001000a92"
    "0f80093c50004b2d1800601121482a01000d2991000000001400201100000000"
    "040000100000000031002b2d0e00601500000000405115000059150021504b01"
    "21504901ffff4a251b0049015d000b820000000031006b290400601512a80000"
    "020000105d0003a2211820010c95000800000000e0ffa5240300a1041100a228"
    "212800000100022402004014000000001000052443280500b89300084500a524"
    "5c008290000000003100592c0200201700000000300002249c94010800000000"
    "5c008290000000003100592c020020170000000030000224a994010800000000"
    "5c002292000000003100592c02002017000000003000022400c1010800000000"
    "5c002292000000003100592c020020170000000030000224b3d0010800000000"
    "5c002292000000003100592c02002017000000003000022481e1010800000000"
    "5c000392000000003100792c0200201700000000300003249322020800000000"
    "1780083ce42108811780093c1a000011e021298d1800801040008a2c16004011"
    "000000001400201100000000010029910f800b3c50002a2d0f00401121586901"
    "500d6b91000000000b0060110000000019008b00124000001000082542210800"
    "020080144000892c0100042402002015000000003f0004240800e00300000000"
    "21c8e00338ba030c0000000021f82003ffff02241ed900081480013c0f80083c"
    "b64e0008a00d04a1e8ffbd271400bfaf1780083c032208811780093c0a000015"
    "f72129810f800a3ca00d4a91020020114b000b244e000b2403004b1100000000"
    "ae4b000c00000000054c000c000000001400bf8f1800bd270800e00300000000"
    "0f80083c000808250f80093ca00d2991801f0a3c24004a8d00000b9502000c95"
    "0a00601104000825fbff801100000d9502000e95ffff8c25fbff691504000825"
    "2168aa01f8ff00100000aea50457000800000000"
)
