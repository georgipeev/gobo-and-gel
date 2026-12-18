"""Level definitions, optics engine, and puzzle verifier for Gobo & Gel.

Optics algebra:
- Internal backdrop grid: 24x16 sub-cells (rendered as 12x8 major cells).
- Depth stops:
    0 = Upstage  (0.5x Halved:  1 sub-cell per gobo pixel)
    1 = Midstage (1.0x Normal:  2 sub-cells per gobo pixel = 1 major cell)
    2 = Downstage(2.0x Doubled: 4 sub-cells per gobo pixel = 2 major cells)
- Gels stacked on a lamp: subtractive RGB bitwise AND (baseColor & gel1 & gel2 ...).
- Gobos stacked on a lamp: spatial bitwise AND (intersection of open holes).
- Beams overlapping on the cyclorama: additive RGB bitwise OR.
"""

from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any

GRID_W = 24
GRID_H = 16
MAJOR_W = 12
MAJOR_H = 8

# RGB channel bitmasks
COLOR_BLACK = 0
COLOR_RED = 1
COLOR_GREEN = 2
COLOR_YELLOW = 3
COLOR_BLUE = 4
COLOR_MAGENTA = 5
COLOR_CYAN = 6
COLOR_WHITE = 7


def parse_pattern(rows: list[str]) -> list[list[int]]:
    """Convert ASCII pattern ('#' = cutout/open, '.' = opaque) to 2D int grid."""
    return [[1 if ch == "#" else 0 for ch in row.strip()] for row in rows]


def transform_pattern(grid: list[list[int]], rot: int = 0, flip: bool = False) -> list[list[int]]:
    """Apply canonical D4 transform: rotate CW `rot` times (0..3), then optionally flip H.

    Matches screen-space UI controls:
      - Rotate 90 CW: rot = (rot + (3 if flip else 1)) % 4
      - Flip H:       flip = not flip
      - Flip V:       rot = (rot + 2) % 4; flip = not flip
    """
    n = len(grid)
    out = [row[:] for row in grid]
    for _ in range(rot % 4):
        out = [[out[n - 1 - c][r] for c in range(n)] for r in range(n)]
    if flip:
        out = [row[::-1] for row in out]
    return out


def effective_lamp_color(base_color: int, gels: list[int]) -> int:
    """Subtractive multi-gel filtering: base_color & gel1 & gel2 & ..."""
    c = base_color & 7
    for g in gels:
        c &= (g & 7)
    return c


def project_state(level: dict[str, Any], lamp_states: list[dict[str, Any]]) -> list[list[int]]:
    """Compute the 24x16 RGB bitmask grid projected on the cyclorama."""
    canvas = [[0] * GRID_W for _ in range(GRID_H)]
    gobo_map = {g["id"]: g["pattern"] for g in level["gobos"]}
    gel_map = {g["id"]: g["color"] for g in level.get("gels", [])}

    for lamp_def, st in zip(level["lamps"], lamp_states):
        if not st.get("on", True):
            continue

        # Effective color (baseColor & fixedGels & placedGels)
        gel_masks = list(lamp_def.get("fixedGels", []))
        for gel_id in st.get("gels", []):
            if gel_id in gel_map:
                gel_masks.append(gel_map[gel_id])
        color = effective_lamp_color(lamp_def["baseColor"], gel_masks)
        if color == 0:
            continue

        stop = lamp_def["stops"][st["stopIndex"]]
        size = lamp_def["goboSize"]
        scale = 1 << stop["depth"]  # 0->1 (0.5x), 1->2 (1x), 2->4 (2x)

        # Combine stacked gobos via spatial AND (empty slots = fully open beam)
        mask = [[1] * size for _ in range(size)]
        for placed in st.get("slots", []):
            if placed is None:
                continue
            pat = gobo_map[placed["goboId"]]
            if len(pat) != size:
                raise ValueError(f"Gobo {placed['goboId']} size mismatch for lamp {lamp_def['id']}")
            tpat = transform_pattern(pat, placed.get("rot", 0), placed.get("flip", False))
            for r in range(size):
                for c in range(size):
                    mask[r][c] &= tpat[r][c]

        proj_w = size * scale
        proj_h = size * scale
        x0 = stop["cx"] - proj_w // 2
        y0 = stop["cy"] - proj_h // 2

        for r in range(size):
            for c in range(size):
                if not mask[r][c]:
                    continue
                for dy in range(scale):
                    yy = y0 + r * scale + dy
                    if not (0 <= yy < GRID_H):
                        continue
                    for dx in range(scale):
                        xx = x0 + c * scale + dx
                        if 0 <= xx < GRID_W:
                            canvas[yy][xx] |= color

    return canvas


def _build_level(raw: dict[str, Any]) -> dict[str, Any]:
    """Attach computed target grid from canonical solution and verify integrity."""
    level = {
        "id": raw["id"],
        "cueNumber": raw["cueNumber"],
        "playTitle": raw["playTitle"],
        "sceneTitle": raw["sceneTitle"],
        "act": raw.get("act", "Act I"),
        "subtitle": raw["subtitle"],
        "briefing": raw["briefing"],
        "backdrop": raw["backdrop"],
        "music": raw["music"],
        "themeAccent": raw["themeAccent"],
        "propsTheme": raw["propsTheme"],
        "parMoves": raw["parMoves"],
        "lamps": raw["lamps"],
        "gobos": [
            {
                "id": g["id"],
                "name": g["name"],
                "size": len(g["rows"]),
                "pattern": parse_pattern(g["rows"]),
            }
            for g in raw["gobos"]
        ],
        "gels": raw.get("gels", []),
        "initialState": raw["initialState"],
        "_solution": raw["solution"],
    }
    level["target"] = project_state(level, raw["solution"])
    return level


RAW_LEVELS: list[dict[str, Any]] = [
    # ------------------------------------------------------------------
    # CUE 1: ROMEO & JULIET — Verona Balcony
    # Gentle intro: 2 lamps (Red, Blue), 3x3 gobos, horizontal rails, 1 slot each.
    # NO beam overlap yet — focuses purely on sliding battens, slotting gobos,
    # and rotating a stencil to match the target shapes cleanly.
    # ------------------------------------------------------------------
    {
        "id": "cue-1-romeo-juliet",
        "cueNumber": 1,
        "playTitle": "Romeo & Juliet",
        "sceneTitle": "Verona Balcony",
        "subtitle": "Act II, Scene II — Moonlight Over Verona",
        "briefing": (
            "Slide the ruby and cobalt spotlights along their battens, slot the "
            "cutout gobos, and rotate them to illuminate the Verona balcony arch "
            "and rising moon."
        ),
        "backdrop": "static/assets/backdrops/cue1_romeo_juliet.jpg",
        "music": "static/assets/audio/cue1_romeo_juliet.wav",
        "themeAccent": "#e11d48",
        "propsTheme": "verona",
        "parMoves": 5,
        "lamps": [
            {
                "id": "lamp-r",
                "name": "Batten L — Ruby",
                "baseColor": COLOR_RED,
                "fixedGels": [],
                "goboSize": 3,
                "goboSlots": 1,
                "gelSlots": 0,
                "lane": 0,
                "railType": "horizontal",
                "stops": [
                    {"id": "r0", "cx": 5, "cy": 9, "depth": 1, "label": "Stage R2"},
                    {"id": "r1", "cx": 7, "cy": 9, "depth": 1, "label": "Stage R1"},
                    {"id": "r2", "cx": 9, "cy": 9, "depth": 1, "label": "Center-R"},
                    {"id": "r3", "cx": 11, "cy": 9, "depth": 1, "label": "Center"},
                    {"id": "r4", "cx": 13, "cy": 9, "depth": 1, "label": "Center-L"},
                ],
            },
            {
                "id": "lamp-b",
                "name": "Batten R — Cobalt",
                "baseColor": COLOR_BLUE,
                "fixedGels": [],
                "goboSize": 3,
                "goboSlots": 1,
                "gelSlots": 0,
                "lane": 1,
                "railType": "horizontal",
                "stops": [
                    {"id": "b0", "cx": 11, "cy": 7, "depth": 1, "label": "Center"},
                    {"id": "b1", "cx": 13, "cy": 7, "depth": 1, "label": "Center-L"},
                    {"id": "b2", "cx": 15, "cy": 7, "depth": 1, "label": "Stage L1"},
                    {"id": "b3", "cx": 17, "cy": 7, "depth": 1, "label": "Stage L2"},
                    {"id": "b4", "cx": 19, "cy": 7, "depth": 1, "label": "Stage L3"},
                ],
            },
        ],
        "gobos": [
            {
                "id": "g1-arch",
                "name": "Verona Arch",
                "rows": [
                    ".#.",
                    "###",
                    "#.#",
                ],
            },
            {
                "id": "g1-moon",
                "name": "Balcony Moon",
                "rows": [
                    "##.",
                    "#..",
                    "###",
                ],
            },
        ],
        "initialState": [
            {"stopIndex": 0, "on": True, "slots": [None], "gels": []},
            {"stopIndex": 4, "on": True, "slots": [None], "gels": []},
        ],
        "solution": [
            {
                "stopIndex": 2,  # cx=9, cy=9 -> major cols 3..6, rows 3..6 (no overlap!)
                "on": True,
                "slots": [{"goboId": "g1-arch", "rot": 0, "flip": False}],
                "gels": [],
            },
            {
                "stopIndex": 3,  # cx=17, cy=7 -> major cols 7..10, rows 2..5 (clean 1-col gap!)
                "on": True,
                "slots": [{"goboId": "g1-moon", "rot": 1, "flip": False}],
                "gels": [],
            },
        ],
    },
    # ------------------------------------------------------------------
    # CUE 2: A MIDSUMMER NIGHT'S DREAM — Enchanted Wood
    # 3 lamps (R, G, B), 3x3 gobos, 4 gobos in tray (1 decoy).
    # Introduces full RGB mixing: Yellow (R+G), Cyan (G+B), Magenta (R+B).
    # ------------------------------------------------------------------
    {
        "id": "cue-2-midsummer",
        "cueNumber": 2,
        "playTitle": "A Midsummer Night's Dream",
        "sceneTitle": "Enchanted Wood",
        "subtitle": "Act II, Scene I — Fairy Lantern Glade",
        "briefing": (
            "Now try overlapping beams! Blend Red + Green into golden Yellow "
            "and Green + Blue into moonlit Cyan through the oak canopy. One "
            "extra gobo in your case isn't needed."
        ),
        "backdrop": "static/assets/backdrops/cue2_midsummer.jpg",
        "music": "static/assets/audio/cue2_midsummer.wav",
        "themeAccent": "#10b981",
        "propsTheme": "forest",
        "parMoves": 9,
        "lamps": [
            {
                "id": "lamp-r",
                "name": "Amber-Red Spot",
                "baseColor": COLOR_RED,
                "fixedGels": [],
                "goboSize": 3,
                "goboSlots": 1,
                "gelSlots": 0,
                "lane": 0,
                "railType": "horizontal",
                "stops": [
                    {"id": "r0", "cx": 7, "cy": 7, "depth": 1, "label": "Pos 1"},
                    {"id": "r1", "cx": 9, "cy": 7, "depth": 1, "label": "Pos 2"},
                    {"id": "r2", "cx": 11, "cy": 7, "depth": 1, "label": "Pos 3"},
                    {"id": "r3", "cx": 13, "cy": 7, "depth": 1, "label": "Pos 4"},
                ],
            },
            {
                "id": "lamp-g",
                "name": "Emerald Canopy",
                "baseColor": COLOR_GREEN,
                "fixedGels": [],
                "goboSize": 3,
                "goboSlots": 1,
                "gelSlots": 0,
                "lane": 1,
                "railType": "horizontal",
                "stops": [
                    {"id": "g0", "cx": 9, "cy": 9, "depth": 1, "label": "Pos 1"},
                    {"id": "g1", "cx": 11, "cy": 9, "depth": 1, "label": "Pos 2"},
                    {"id": "g2", "cx": 13, "cy": 9, "depth": 1, "label": "Pos 3"},
                    {"id": "g3", "cx": 15, "cy": 9, "depth": 1, "label": "Pos 4"},
                ],
            },
            {
                "id": "lamp-b",
                "name": "Moonbeam Blue",
                "baseColor": COLOR_BLUE,
                "fixedGels": [],
                "goboSize": 3,
                "goboSlots": 1,
                "gelSlots": 0,
                "lane": 2,
                "railType": "horizontal",
                "stops": [
                    {"id": "b0", "cx": 11, "cy": 7, "depth": 1, "label": "Pos 1"},
                    {"id": "b1", "cx": 13, "cy": 7, "depth": 1, "label": "Pos 2"},
                    {"id": "b2", "cx": 15, "cy": 7, "depth": 1, "label": "Pos 3"},
                    {"id": "b3", "cx": 17, "cy": 7, "depth": 1, "label": "Pos 4"},
                ],
            },
        ],
        "gobos": [
            {
                "id": "g2-lantern",
                "name": "Fairy Lantern",
                "rows": [
                    ".#.",
                    "###",
                    ".#.",
                ],
            },
            {
                "id": "g2-bough",
                "name": "Oak Bough",
                "rows": [
                    "###",
                    ".##",
                    "..#",
                ],
            },
            {
                "id": "g2-wing",
                "name": "Puck's Wing",
                "rows": [
                    "#..",
                    "##.",
                    "###",
                ],
            },
            {
                "id": "g2-hollow",
                "name": "Tree Hollow",
                "rows": [
                    "###",
                    "#.#",
                    "###",
                ],
            },
        ],
        "initialState": [
            {"stopIndex": 0, "on": True, "slots": [None], "gels": []},
            {"stopIndex": 0, "on": True, "slots": [None], "gels": []},
            {"stopIndex": 3, "on": True, "slots": [None], "gels": []},
        ],
        "solution": [
            {
                "stopIndex": 1,  # cx=9, cy=7
                "on": True,
                "slots": [{"goboId": "g2-wing", "rot": 2, "flip": False}],
                "gels": [],
            },
            {
                "stopIndex": 1,  # cx=11, cy=9
                "on": True,
                "slots": [{"goboId": "g2-lantern", "rot": 0, "flip": False}],
                "gels": [],
            },
            {
                "stopIndex": 1,  # cx=13, cy=7 -> overlaps Green into Cyan and Red into Yellow/Magenta!
                "on": True,
                "slots": [{"goboId": "g2-bough", "rot": 1, "flip": False}],
                "gels": [],
            },
        ],
    },
    # ------------------------------------------------------------------
    # CUE 3: HAMLET — Elsinore Ramparts
    # 2 lamps (Blue, Green), 4x4 gobos, 2 gobo slots each!
    # Introduces gobo stacking (spatial AND intersection).
    # ------------------------------------------------------------------
    {
        "id": "cue-3-hamlet",
        "cueNumber": 3,
        "playTitle": "Hamlet",
        "sceneTitle": "Elsinore Ramparts",
        "subtitle": "Act I, Scene IV — The Ghost on the Battlements",
        "briefing": (
            "Each lamp now holds TWO gobo slots. Stack two stencils in the same "
            "spotlight to intersect their cutouts and carve crisp battlements "
            "and spectral cyan arches."
        ),
        "backdrop": "static/assets/backdrops/cue3_hamlet.jpg",
        "music": "static/assets/audio/cue3_hamlet.wav",
        "themeAccent": "#38bdf8",
        "propsTheme": "elsinore",
        "parMoves": 10,
        "lamps": [
            {
                "id": "lamp-b",
                "name": "Rampart Cobalt",
                "baseColor": COLOR_BLUE,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 2,
                "gelSlots": 0,
                "lane": 0,
                "railType": "horizontal",
                "stops": [
                    {"id": "b0", "cx": 8, "cy": 8, "depth": 1, "label": "West"},
                    {"id": "b1", "cx": 10, "cy": 8, "depth": 1, "label": "Mid-W"},
                    {"id": "b2", "cx": 12, "cy": 8, "depth": 1, "label": "Center"},
                    {"id": "b3", "cx": 14, "cy": 8, "depth": 1, "label": "Mid-E"},
                    {"id": "b4", "cx": 16, "cy": 8, "depth": 1, "label": "East"},
                ],
            },
            {
                "id": "lamp-g",
                "name": "Spectral Emerald",
                "baseColor": COLOR_GREEN,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 2,
                "gelSlots": 0,
                "lane": 1,
                "railType": "horizontal",
                "stops": [
                    {"id": "g0", "cx": 8, "cy": 8, "depth": 1, "label": "West"},
                    {"id": "g1", "cx": 10, "cy": 8, "depth": 1, "label": "Mid-W"},
                    {"id": "g2", "cx": 12, "cy": 8, "depth": 1, "label": "Center"},
                    {"id": "g3", "cx": 14, "cy": 8, "depth": 1, "label": "Mid-E"},
                    {"id": "g4", "cx": 16, "cy": 8, "depth": 1, "label": "East"},
                ],
            },
        ],
        "gobos": [
            {
                "id": "g3-crenel",
                "name": "Crenellations",
                "rows": [
                    "#.##",
                    "####",
                    "####",
                    "#..#",
                ],
            },
            {
                "id": "g3-arch",
                "name": "Gothic Gate",
                "rows": [
                    ".##.",
                    "####",
                    "#.##",
                    "#..#",
                ],
            },
            {
                "id": "g3-bars",
                "name": "Tower Slits",
                "rows": [
                    "####",
                    ".##.",
                    "####",
                    "####",
                ],
            },
            {
                "id": "g3-crown",
                "name": "Denmark Crown",
                "rows": [
                    "#..#",
                    "####",
                    ".##.",
                    "####",
                ],
            },
        ],
        "initialState": [
            {"stopIndex": 0, "on": True, "slots": [None, None], "gels": []},
            {"stopIndex": 4, "on": True, "slots": [None, None], "gels": []},
        ],
        "solution": [
            {
                "stopIndex": 1,  # cx=10, cy=8
                "on": True,
                "slots": [
                    {"goboId": "g3-crenel", "rot": 0, "flip": False},
                    {"goboId": "g3-bars", "rot": 0, "flip": False},
                ],
                "gels": [],
            },
            {
                "stopIndex": 3,  # cx=14, cy=8
                "on": True,
                "slots": [
                    {"goboId": "g3-arch", "rot": 0, "flip": False},
                    {"goboId": "g3-crown", "rot": 0, "flip": False},
                ],
                "gels": [],
            },
        ],
    },
    # ------------------------------------------------------------------
    # CUE 4: THE TEMPEST — Prospero's Island
    # 3 lamps (Blue, Green, Red), 4x4 gobos, 1 slot each.
    # Introduces 3-stop Depth Rails: Upstage (0.5x), Midstage (1x), Downstage (2x)!
    # ------------------------------------------------------------------
    {
        "id": "cue-4-tempest",
        "cueNumber": 4,
        "playTitle": "The Tempest",
        "sceneTitle": "Prospero's Island",
        "subtitle": "Act I, Scene I — Storm Over the Strait",
        "briefing": (
            "Step lamps Upstage (0.5×) for fine beacon details or Downstage (2×) "
            "to wash the entire cyclorama in towering storm waves."
        ),
        "backdrop": "static/assets/backdrops/cue4_tempest.jpg",
        "music": "static/assets/audio/cue4_tempest.wav",
        "themeAccent": "#0ea5e9",
        "propsTheme": "tempest",
        "parMoves": 10,
        "lamps": [
            {
                "id": "lamp-b",
                "name": "Tempest Surge — Blue",
                "baseColor": COLOR_BLUE,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 1,
                "gelSlots": 0,
                "lane": 0,
                "railType": "depth",
                "stops": [
                    {"id": "b-up", "cx": 12, "cy": 8, "depth": 0, "label": "Upstage 0.5×"},
                    {"id": "b-mid", "cx": 12, "cy": 8, "depth": 1, "label": "Midstage 1×"},
                    {"id": "b-dn", "cx": 12, "cy": 8, "depth": 2, "label": "Downstage 2×"},
                ],
            },
            {
                "id": "lamp-g",
                "name": "Lightning Bolt — Green",
                "baseColor": COLOR_GREEN,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 1,
                "gelSlots": 0,
                "lane": 1,
                "railType": "horizontal",
                "stops": [
                    {"id": "g0", "cx": 8, "cy": 8, "depth": 1, "label": "Port"},
                    {"id": "g1", "cx": 12, "cy": 8, "depth": 1, "label": "Midship"},
                    {"id": "g2", "cx": 16, "cy": 8, "depth": 1, "label": "Starboard"},
                ],
            },
            {
                "id": "lamp-r",
                "name": "Beacon Lantern — Red",
                "baseColor": COLOR_RED,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 1,
                "gelSlots": 0,
                "lane": 2,
                "railType": "grid",
                "stops": [
                    {"id": "r-l-up", "cx": 10, "cy": 8, "depth": 0, "label": "L · 0.5×"},
                    {"id": "r-c-up", "cx": 12, "cy": 8, "depth": 0, "label": "C · 0.5×"},
                    {"id": "r-r-up", "cx": 14, "cy": 8, "depth": 0, "label": "R · 0.5×"},
                    {"id": "r-l-mid", "cx": 10, "cy": 8, "depth": 1, "label": "L · 1×"},
                    {"id": "r-c-mid", "cx": 12, "cy": 8, "depth": 1, "label": "C · 1×"},
                    {"id": "r-r-mid", "cx": 14, "cy": 8, "depth": 1, "label": "R · 1×"},
                ],
            },
        ],
        "gobos": [
            {
                "id": "g4-waves",
                "name": "Storm Swell",
                "rows": [
                    "#..#",
                    "....",
                    ".##.",
                    "####",
                ],
            },
            {
                "id": "g4-bolt",
                "name": "Tempest Bolt",
                "rows": [
                    "..#.",
                    ".##.",
                    "..#.",
                    ".#..",
                ],
            },
            {
                "id": "g4-compass",
                "name": "Ship Beacon",
                "rows": [
                    ".##.",
                    "####",
                    "####",
                    ".##.",
                ],
            },
        ],
        "initialState": [
            {"stopIndex": 1, "on": True, "slots": [None], "gels": []},
            {"stopIndex": 0, "on": True, "slots": [None], "gels": []},
            {"stopIndex": 5, "on": True, "slots": [None], "gels": []},
        ],
        "solution": [
            {
                "stopIndex": 2,  # Downstage 2x (covers 8x8 major cells!)
                "on": True,
                "slots": [{"goboId": "g4-waves", "rot": 0, "flip": False}],
                "gels": [],
            },
            {
                "stopIndex": 1,  # Midstage 1x center
                "on": True,
                "slots": [{"goboId": "g4-bolt", "rot": 0, "flip": True}],
                "gels": [],
            },
            {
                "stopIndex": 0,  # Upstage 0.5x left-center (cx=10, cy=8)
                "on": True,
                "slots": [{"goboId": "g4-compass", "rot": 0, "flip": False}],
                "gels": [],
            },
        ],
    },
    # ------------------------------------------------------------------
    # CUE 5: MACBETH — The Blasted Heath
    # 3 lamps (R, G, B), 4x4 gobos, stacking + depth rail + White (R+G+B).
    # ------------------------------------------------------------------
    {
        "id": "cue-5-macbeth",
        "cueNumber": 5,
        "playTitle": "Macbeth",
        "sceneTitle": "The Blasted Heath",
        "subtitle": "Act IV, Scene I — Cauldron & Highland Moon",
        "briefing": (
            "Combine gobo stacking with depth scaling to raise the glowing "
            "cauldron ring and converge all three beams into a stark white "
            "Highland moonbeam."
        ),
        "backdrop": "static/assets/backdrops/cue5_macbeth.jpg",
        "music": "static/assets/audio/cue5_macbeth.wav",
        "themeAccent": "#a855f7",
        "propsTheme": "macbeth",
        "parMoves": 12,
        "lamps": [
            {
                "id": "lamp-r",
                "name": "Hearth Crimson",
                "baseColor": COLOR_RED,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 2,
                "gelSlots": 0,
                "lane": 0,
                "railType": "horizontal",
                "stops": [
                    {"id": "r0", "cx": 8, "cy": 8, "depth": 1, "label": "West"},
                    {"id": "r1", "cx": 12, "cy": 8, "depth": 1, "label": "Center"},
                    {"id": "r2", "cx": 16, "cy": 8, "depth": 1, "label": "East"},
                ],
            },
            {
                "id": "lamp-g",
                "name": "Cauldron Viridian",
                "baseColor": COLOR_GREEN,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 2,
                "gelSlots": 0,
                "lane": 1,
                "railType": "grid",
                "stops": [
                    {"id": "g-c-up", "cx": 12, "cy": 8, "depth": 0, "label": "C · 0.5×"},
                    {"id": "g-l-mid", "cx": 10, "cy": 8, "depth": 1, "label": "W · 1×"},
                    {"id": "g-c-mid", "cx": 12, "cy": 8, "depth": 1, "label": "C · 1×"},
                    {"id": "g-r-mid", "cx": 14, "cy": 8, "depth": 1, "label": "E · 1×"},
                ],
            },
            {
                "id": "lamp-b",
                "name": "Highland Moon — Blue",
                "baseColor": COLOR_BLUE,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 1,
                "gelSlots": 0,
                "lane": 2,
                "railType": "depth",
                "stops": [
                    {"id": "b-up", "cx": 12, "cy": 8, "depth": 0, "label": "Upstage 0.5×"},
                    {"id": "b-mid", "cx": 12, "cy": 8, "depth": 1, "label": "Midstage 1×"},
                    {"id": "b-dn", "cx": 12, "cy": 8, "depth": 2, "label": "Downstage 2×"},
                ],
            },
        ],
        "gobos": [
            {
                "id": "g5-ring",
                "name": "Cauldron Rim",
                "rows": [
                    ".##.",
                    "####",
                    "####",
                    ".##.",
                ],
            },
            {
                "id": "g5-dagger",
                "name": "Dagger Slit",
                "rows": [
                    ".##.",
                    ".##.",
                    "####",
                    ".##.",
                ],
            },
            {
                "id": "g5-mist",
                "name": "Heath Mist",
                "rows": [
                    "####",
                    ".##.",
                    ".##.",
                    "####",
                ],
            },
            {
                "id": "g5-flame",
                "name": "Hearth Flame",
                "rows": [
                    ".#..",
                    "###.",
                    "####",
                    ".##.",
                ],
            },
            {
                "id": "g5-moon",
                "name": "Highland Moon",
                "rows": [
                    "#..#",
                    ".##.",
                    ".##.",
                    "..#.",
                ],
            },
        ],
        "initialState": [
            {"stopIndex": 0, "on": True, "slots": [None, None], "gels": []},
            {"stopIndex": 1, "on": True, "slots": [None, None], "gels": []},
            {"stopIndex": 0, "on": True, "slots": [None], "gels": []},
        ],
        "solution": [
            {
                "stopIndex": 1,  # Center 1x
                "on": True,
                "slots": [
                    {"goboId": "g5-ring", "rot": 0, "flip": False},
                    {"goboId": "g5-flame", "rot": 0, "flip": False},
                ],
                "gels": [],
            },
            {
                "stopIndex": 2,  # Center 1x
                "on": True,
                "slots": [
                    {"goboId": "g5-dagger", "rot": 0, "flip": False},
                    {"goboId": "g5-mist", "rot": 0, "flip": False},
                ],
                "gels": [],
            },
            {
                "stopIndex": 2,  # Downstage 2x: spans full 8x8 height with asymmetric Highland peaks + White core!
                "on": True,
                "slots": [{"goboId": "g5-moon", "rot": 1, "flip": False}],
                "gels": [],
            },
        ],
    },
    # ------------------------------------------------------------------
    # CUE 6: THE PHANTOM OF THE OPERA — Paris Opera House
    # Grand Act I Finale: 3 lamps, all 3 depth scales (0.5x, 1x, 2x),
    # 2-slot stacking, and full 7-color RGB opera chandelier & arch!
    # ------------------------------------------------------------------
    {
        "id": "cue-6-phantom",
        "cueNumber": 6,
        "playTitle": "The Phantom of the Opera",
        "sceneTitle": "Paris Opera House",
        "subtitle": "Act I Finale — The Grand Chandelier",
        "briefing": (
            "The opening night finale. Frame the velvet opera arch at 2× depth, "
            "sculpt the golden chandelier with stacked gobos, and pinpoint the "
            "crystal heart at 0.5× Upstage."
        ),
        "backdrop": "static/assets/backdrops/cue6_phantom.jpg",
        "music": "static/assets/audio/cue6_phantom.wav",
        "themeAccent": "#f59e0b",
        "propsTheme": "opera",
        "parMoves": 14,
        "lamps": [
            {
                "id": "lamp-r",
                "name": "Velvet Crimson",
                "baseColor": COLOR_RED,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 2,
                "gelSlots": 0,
                "lane": 0,
                "railType": "depth",
                "stops": [
                    {"id": "r-up", "cx": 12, "cy": 8, "depth": 0, "label": "Upstage 0.5×"},
                    {"id": "r-mid", "cx": 12, "cy": 8, "depth": 1, "label": "Midstage 1×"},
                    {"id": "r-dn", "cx": 12, "cy": 8, "depth": 2, "label": "Downstage 2×"},
                ],
            },
            {
                "id": "lamp-g",
                "name": "Gilded Gold (Green)",
                "baseColor": COLOR_GREEN,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 2,
                "gelSlots": 0,
                "lane": 1,
                "railType": "horizontal",
                "stops": [
                    {"id": "g0", "cx": 8, "cy": 8, "depth": 1, "label": "Box Left"},
                    {"id": "g1", "cx": 12, "cy": 8, "depth": 1, "label": "Center Stage"},
                    {"id": "g2", "cx": 16, "cy": 8, "depth": 1, "label": "Box Right"},
                ],
            },
            {
                "id": "lamp-b",
                "name": "Crystal Heart — Blue",
                "baseColor": COLOR_BLUE,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 2,
                "gelSlots": 0,
                "lane": 2,
                "railType": "grid",
                "stops": [
                    {"id": "b-l-up", "cx": 10, "cy": 8, "depth": 0, "label": "L · 0.5×"},
                    {"id": "b-c-up", "cx": 12, "cy": 8, "depth": 0, "label": "C · 0.5×"},
                    {"id": "b-r-up", "cx": 14, "cy": 8, "depth": 0, "label": "R · 0.5×"},
                    {"id": "b-c-mid", "cx": 12, "cy": 8, "depth": 1, "label": "C · 1×"},
                ],
            },
        ],
        "gobos": [
            {
                "id": "g6-proscenium",
                "name": "Opera Arch",
                "rows": [
                    "####",
                    "####",
                    "#..#",
                    "####",
                ],
            },
            {
                "id": "g6-drapes",
                "name": "Grand Valance",
                "rows": [
                    "####",
                    ".##.",
                    ".##.",
                    "#..#",
                ],
            },
            {
                "id": "g6-tiers",
                "name": "Chandelier Tiers",
                "rows": [
                    ".##.",
                    "####",
                    ".##.",
                    "####",
                ],
            },
            {
                "id": "g6-sconces",
                "name": "Candle Arms",
                "rows": [
                    "####",
                    "####",
                    "####",
                    ".##.",
                ],
            },
            {
                "id": "g6-mask",
                "name": "Phantom Mask",
                "rows": [
                    ".##.",
                    "#.##",
                    "####",
                    ".##.",
                ],
            },
        ],
        "initialState": [
            {"stopIndex": 1, "on": True, "slots": [None, None], "gels": []},
            {"stopIndex": 0, "on": True, "slots": [None, None], "gels": []},
            {"stopIndex": 3, "on": True, "slots": [None, None], "gels": []},
        ],
        "solution": [
            {
                "stopIndex": 2,  # Downstage 2x: grand crimson opera frame + corners
                "on": True,
                "slots": [
                    {"goboId": "g6-proscenium", "rot": 0, "flip": False},
                    {"goboId": "g6-drapes", "rot": 0, "flip": False},
                ],
                "gels": [],
            },
            {
                "stopIndex": 1,  # Center 1x: golden chandelier silhouette
                "on": True,
                "slots": [
                    {"goboId": "g6-tiers", "rot": 0, "flip": False},
                    {"goboId": "g6-sconces", "rot": 0, "flip": False},
                ],
                "gels": [],
            },
            {
                "stopIndex": 1,  # Upstage 0.5x center: crisp crystal Phantom mask in White/Cyan/Blue!
                "on": True,
                "slots": [{"goboId": "g6-mask", "rot": 0, "flip": False}, None],
                "gels": [],
            },
        ],
    },
]

LEVELS: list[dict[str, Any]] = [_build_level(raw) for raw in RAW_LEVELS]


def get_public_levels() -> list[dict[str, Any]]:
    """Return levels without leaking canonical solutions or gobo order to the browser."""
    public = []
    for lv in LEVELS:
        copy = {k: v for k, v in lv.items() if k != "_solution"}
        gobos = list(lv["gobos"])
        random.shuffle(gobos)
        copy["gobos"] = gobos
        public.append(copy)
    return public


def verify_all_levels() -> list[str]:
    """Validate every cue's canonical solution, inventory rules, and non-triviality."""
    report: list[str] = []
    for lv in LEVELS:
        sol = lv["_solution"]
        target = lv["target"]
        init_proj = project_state(lv, lv["initialState"])
        sol_proj = project_state(lv, sol)

        assert sol_proj == target, f"{lv['id']}: solution projection mismatch"
        assert init_proj != target, f"{lv['id']}: initial state already solves the cue!"

        # Check unique gobo inventory usage & valid stops & non-empty contribution
        used_gobos: set[str] = set()
        valid_gobo_ids = {g["id"] for g in lv["gobos"]}
        for idx, (lamp_def, st) in enumerate(zip(lv["lamps"], sol)):
            assert 0 <= st["stopIndex"] < len(lamp_def["stops"]), (
                f"{lv['id']} lamp {idx}: invalid stopIndex"
            )
            assert len(st["slots"]) <= lamp_def["goboSlots"], (
                f"{lv['id']} lamp {idx}: exceeds goboSlots"
            )
            for slot in st["slots"]:
                if slot is None:
                    continue
                gid = slot["goboId"]
                assert gid in valid_gobo_ids, f"{lv['id']}: unknown gobo {gid}"
                assert gid not in used_gobos, f"{lv['id']}: duplicate gobo {gid}"
                used_gobos.add(gid)

            # Verify turning this lamp off changes the output (lamp is essential)
            alt = [dict(s) for s in sol]
            alt[idx] = {**sol[idx], "on": False}
            assert project_state(lv, alt) != target, (
                f"{lv['id']}: lamp {lamp_def['id']} is redundant!"
            )

            # Verify no empty-slot shortcut exists on any stop for lamps that use gobos
            if any(slot is not None for slot in st["slots"]):
                for stop_i in range(len(lamp_def["stops"])):
                    alt_empty = [dict(s) for s in sol]
                    alt_empty[idx] = {
                        **sol[idx],
                        "stopIndex": stop_i,
                        "slots": [None] * lamp_def["goboSlots"],
                    }
                    assert project_state(lv, alt_empty) != target, (
                        f"{lv['id']}: lamp {lamp_def['id']} can be solved without gobos at stop {stop_i}!"
                    )

        colors_present = sorted({c for row in target for c in row if c != 0})
        lit_cells = sum(1 for row in target for c in row if c != 0)
        report.append(
            f"Cue {lv['cueNumber']} ({lv['playTitle']}): OK — "
            f"{lit_cells} lit sub-cells, colors={colors_present}, "
            f"used {len(used_gobos)}/{len(lv['gobos'])} gobos"
        )
    return report


if __name__ == "__main__":
    for line in verify_all_levels():
        print(line)
