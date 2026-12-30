"""Recolouring the player. Cosmetic only.

The colours are data in memory: the game loads a graphics file per character and
form, and draws from the palette bank at its start. A hook repaints entries of
that bank each time the file is loaded, so nothing outside the program file has
to be patched.

Presets and the repainting itself are the ones Mega Man X5 and X6 use: an entry
keeps its brightness and takes the preset's hue and saturation, so shading and
outlines survive. Faces and skin are never repainted. The colours X takes on with
a special weapon selected are the weapon's and stay as they are.
"""
import colorsys
import random
from typing import NamedTuple

from . import names

VANILLA, RANDOM = "vanilla", "random"
# host.yaml only: "I have not chosen anything here".
UNSET = "unset"

PRESETS: dict[str, tuple[float, float, float]] = {     # hue, saturation, brightness
    "crimson":  (0.995, 0.90, 1.00),
    "scarlet":  (0.030, 0.92, 1.00),
    "amber":    (0.075, 0.95, 1.02),
    "gold":     (0.115, 0.95, 1.05),
    "olive":    (0.180, 0.70, 0.90),
    "forest":   (0.330, 0.72, 0.88),
    "emerald":  (0.400, 0.80, 0.95),
    "teal":     (0.470, 0.75, 0.95),
    "cyan":     (0.520, 0.80, 1.00),
    "azure":    (0.570, 0.85, 1.00),
    "blue":     (0.615, 0.85, 1.00),
    "indigo":   (0.680, 0.80, 0.95),
    "violet":   (0.780, 0.75, 0.95),
    "magenta":  (0.850, 0.85, 1.00),
    "rose":     (0.920, 0.70, 1.00),
    "silver":   (0.600, 0.10, 1.05),
    "black":    (0.720, 0.45, 0.42),
    "white":    (0.600, 0.05, 1.15),
}
OPTION_KEYS = (VANILLA, *sorted(PRESETS))


class Palette(NamedTuple):
    index: int                          # which palette of the bank
    stock: tuple[int, ...]              # its sixteen colours in the base game
    repaint: tuple[int, ...]            # the entries that take the new colour


class Target(NamedTuple):
    character: int
    archive: int                        # the graphics file, as the game numbers them
    palettes: tuple[Palette, ...]


# Entry layout: X 1-4 face, 5-7 highlight, 8-10 trim, 11 outline, 12-15 body.
# Armor 1-5 accents, 6-9 white plates, 11 jewel, 12-15 blue.
# Zero 1-3 crystal, 4-7 red armor, 8-11 trim, 12-15 hair.
TARGETS: dict[str, Target] = {
    "x": Target(names.X, 0x4B, (
        Palette(0, (0x0000, 0x90BC, 0x8CAC, 0xADFA, 0xC6BB, 0xD306, 0xB623, 0xB124,
                    0xEB17, 0xD672, 0xBD8A, 0x9CC5, 0xEE07, 0xE5A6, 0xD504, 0xBCC4),
                (8, 9, 10, 12, 13, 14, 15)),
        Palette(1, (0x0000, 0xCBBF, 0xA23D, 0xA195, 0x94DD, 0x8CAC, 0xFF9B, 0xDEB4,
                    0xD22F, 0xB969, 0x9CC4, 0xEBC8, 0xF669, 0xEDE7, 0xE124, 0xC4A3),
                (6, 7, 8, 9, 12, 13, 14, 15)))),
    "zero": Target(names.ZERO, 0x4D, (
        Palette(0, (0x0000, 0xBB08, 0x95E3, 0xFE00, 0xB5BD, 0x805E, 0x8012, 0x800C,
                    0xFBDE, 0xE6D5, 0xC1AC, 0xA4A4, 0xCB1E, 0xB219, 0xA173, 0x9F3D),
                (4, 5, 6, 7, 8, 9, 10, 11)),)),
    "ultimate": Target(names.X, 0x4E, (
        Palette(0, (0x0000, 0x94DD, 0x8CAC, 0xADFA, 0xCEFD, 0xF271, 0xDD71, 0xD06C,
                    0xFB9B, 0xDEB4, 0xB969, 0x9CC4, 0xF669, 0xEDE7, 0xD924, 0xC4A3),
                (8, 9, 10, 12, 13, 14, 15)),
        Palette(1, (0x0000, 0xCBBF, 0xA23D, 0xA195, 0x889E, 0x94EB, 0xFF9B, 0xDEB4,
                    0xD22F, 0xB969, 0x9CC4, 0xEBC8, 0xF669, 0xEDC8, 0xC145, 0xACE3),
                (6, 7, 8, 9, 12, 13, 14, 15)))),
}


def _to_rgb(colour: int) -> tuple[float, float, float]:
    return (colour & 0x1F) / 31, (colour >> 5 & 0x1F) / 31, (colour >> 10 & 0x1F) / 31


def _to_bgr555(r: float, g: float, b: float) -> int:
    def q(v: float) -> int:
        return max(0, min(31, round(v * 31)))
    return 0x8000 | q(b) << 10 | q(g) << 5 | q(r)


def repaint(colour: int, preset: str) -> int:
    hue, saturation, brightness = PRESETS[preset]
    _, original, value = colorsys.rgb_to_hsv(*_to_rgb(colour))
    return _to_bgr555(*colorsys.hsv_to_rgb(
        hue, min(1.0, saturation * (0.35 + 0.65 * original)), min(1.0, value * brightness)))


def recolor_pairs(choices: dict[str, str]) -> dict[int, list[tuple[int, int]]]:
    """{graphics file: [(byte offset into the bank, colour)]} for what changes."""
    out: dict[int, list[tuple[int, int]]] = {}
    for name, preset in choices.items():
        if name not in TARGETS or preset not in PRESETS:
            continue
        pairs = [(32 * palette.index + 2 * i, repaint(palette.stock[i], preset))
                 for palette in TARGETS[name].palettes for i in palette.repaint]
        out[TARGETS[name].archive] = pairs
    return out


def settle(seed: dict[str, str], host: dict[str, str], player_name: str) -> dict[str, str]:
    """The colours to use: the seed's own, unless host.yaml names a real one.

    `vanilla` in host.yaml deliberately does nothing. Archipelago writes every
    setting's default into that file, so a word that is there without anybody
    choosing it must not undo what the YAML asked for.
    """
    out = dict(seed)
    dice = random.Random(player_name)
    for name in TARGETS:
        value = str(host.get(name, UNSET)).strip().lower()
        if value == RANDOM:
            value = dice.choice(sorted(PRESETS))
        if value in PRESETS and name in seed:       # only this seed's character
            out[name] = value
    return out
