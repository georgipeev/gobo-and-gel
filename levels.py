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
    # ==================================================================
    # ACT II — SUBTRACTIVE GELS, MULTI-GEL STACKING & COMBO GANTRIES
    # ==================================================================
    # ------------------------------------------------------------------
    # CUE 7: THE WIZARD OF OZ — Emerald City
    # Intro to Gels! White & Yellow lamps with 1 gel slot each.
    # White & Emerald(G) -> Green; Yellow(R+G) & Ruby(R) -> Red; overlap -> Yellow!
    # ------------------------------------------------------------------
    {
        "id": "cue-7-wizard-of-oz",
        "cueNumber": 7,
        "act": "Act II",
        "playTitle": "The Wizard of Oz",
        "sceneTitle": "Emerald City",
        "subtitle": "Act II, Scene I — The Gel Folio Opens",
        "briefing": (
            "Welcome to Act II! Slot colored Gels into your spotlights to filter "
            "their beams subtractively: a Green gel turns White light Emerald, "
            "and a Red gel filters a Yellow lamp down to Ruby."
        ),
        "backdrop": "static/assets/backdrops/cue7_oz.jpg",
        "music": "static/assets/audio/cue7_oz.wav",
        "themeAccent": "#10b981",
        "propsTheme": "oz",
        "parMoves": 7,
        "lamps": [
            {
                "id": "lamp-w",
                "name": "Citadel White",
                "baseColor": COLOR_WHITE,
                "fixedGels": [],
                "goboSize": 3,
                "goboSlots": 1,
                "gelSlots": 1,
                "lane": 0,
                "railType": "horizontal",
                "stops": [
                    {"id": "w0", "cx": 7, "cy": 7, "depth": 1, "label": "West 2"},
                    {"id": "w1", "cx": 9, "cy": 7, "depth": 1, "label": "West 1"},
                    {"id": "w2", "cx": 11, "cy": 7, "depth": 1, "label": "Center"},
                    {"id": "w3", "cx": 13, "cy": 7, "depth": 1, "label": "East 1"},
                    {"id": "w4", "cx": 15, "cy": 7, "depth": 1, "label": "East 2"},
                ],
            },
            {
                "id": "lamp-y",
                "name": "Yellow Brick Lamp",
                "baseColor": COLOR_YELLOW,
                "fixedGels": [],
                "goboSize": 3,
                "goboSlots": 1,
                "gelSlots": 1,
                "lane": 1,
                "railType": "horizontal",
                "stops": [
                    {"id": "y0", "cx": 9, "cy": 9, "depth": 1, "label": "West 1"},
                    {"id": "y1", "cx": 11, "cy": 9, "depth": 1, "label": "Center-W"},
                    {"id": "y2", "cx": 13, "cy": 9, "depth": 1, "label": "Center-E"},
                    {"id": "y3", "cx": 15, "cy": 9, "depth": 1, "label": "East 1"},
                    {"id": "y4", "cx": 17, "cy": 9, "depth": 1, "label": "East 2"},
                ],
            },
        ],
        "gobos": [
            {
                "id": "g7-spire",
                "name": "Emerald Spire",
                "rows": [
                    ".#.",
                    "###",
                    "###",
                ],
            },
            {
                "id": "g7-road",
                "name": "Brick Arch",
                "rows": [
                    "##.",
                    ".##",
                    "###",
                ],
            },
        ],
        "gels": [
            {"id": "gel7-g", "name": "Emerald Gel", "color": COLOR_GREEN},
            {"id": "gel7-r", "name": "Ruby Gel", "color": COLOR_RED},
            {"id": "gel7-b", "name": "Sapphire Gel", "color": COLOR_BLUE},
        ],
        "initialState": [
            {"stopIndex": 0, "on": True, "slots": [None], "gels": [None]},
            {"stopIndex": 4, "on": True, "slots": [None], "gels": [None]},
        ],
        "solution": [
            {
                "stopIndex": 2,  # cx=11, cy=7
                "on": True,
                "slots": [{"goboId": "g7-spire", "rot": 0, "flip": False}],
                "gels": ["gel7-g"],
            },
            {
                "stopIndex": 2,  # cx=13, cy=9
                "on": True,
                "slots": [{"goboId": "g7-road", "rot": 0, "flip": True}],
                "gels": ["gel7-r"],
            },
        ],
    },
    # ------------------------------------------------------------------
    # CUE 8: CYRANO DE BERGERAC — Parisian Courtyard
    # 3 Secondary lamps (Magenta, Cyan, Yellow) + 3 Primary gels (R, G, B).
    # Teaches subtractive compatibility: each secondary lamp transmits only
    # its two component channels!
    # ------------------------------------------------------------------
    {
        "id": "cue-8-cyrano",
        "cueNumber": 8,
        "act": "Act II",
        "playTitle": "Cyrano de Bergerac",
        "sceneTitle": "Parisian Courtyard",
        "subtitle": "Act II, Scene II — Ragueneau's Lanterns",
        "briefing": (
            "Each lamp shines a secondary blend (Magenta, Cyan, or Yellow). "
            "Match each primary gel to a lamp that actually carries its color "
            "channel—otherwise the beam will be blocked!"
        ),
        "backdrop": "static/assets/backdrops/cue8_cyrano.jpg",
        "music": "static/assets/audio/cue8_cyrano.wav",
        "themeAccent": "#ec4899",
        "propsTheme": "cyrano",
        "parMoves": 10,
        "lamps": [
            {
                "id": "lamp-m",
                "name": "Plum Magenta Lamp",
                "baseColor": COLOR_MAGENTA,
                "fixedGels": [],
                "goboSize": 3,
                "goboSlots": 1,
                "gelSlots": 1,
                "lane": 0,
                "railType": "horizontal",
                "stops": [
                    {"id": "m0", "cx": 7, "cy": 7, "depth": 1, "label": "Left 2"},
                    {"id": "m1", "cx": 9, "cy": 7, "depth": 1, "label": "Left 1"},
                    {"id": "m2", "cx": 11, "cy": 7, "depth": 1, "label": "Center"},
                    {"id": "m3", "cx": 13, "cy": 7, "depth": 1, "label": "Right 1"},
                ],
            },
            {
                "id": "lamp-c",
                "name": "Twilight Cyan Lamp",
                "baseColor": COLOR_CYAN,
                "fixedGels": [],
                "goboSize": 3,
                "goboSlots": 1,
                "gelSlots": 1,
                "lane": 1,
                "railType": "horizontal",
                "stops": [
                    {"id": "c0", "cx": 9, "cy": 9, "depth": 1, "label": "Left 1"},
                    {"id": "c1", "cx": 11, "cy": 9, "depth": 1, "label": "Center-L"},
                    {"id": "c2", "cx": 13, "cy": 9, "depth": 1, "label": "Center-R"},
                    {"id": "c3", "cx": 15, "cy": 9, "depth": 1, "label": "Right 1"},
                ],
            },
            {
                "id": "lamp-y",
                "name": "Bistro Yellow Lamp",
                "baseColor": COLOR_YELLOW,
                "fixedGels": [],
                "goboSize": 3,
                "goboSlots": 1,
                "gelSlots": 1,
                "lane": 2,
                "railType": "horizontal",
                "stops": [
                    {"id": "y0", "cx": 11, "cy": 7, "depth": 1, "label": "Center-L"},
                    {"id": "y1", "cx": 13, "cy": 7, "depth": 1, "label": "Center-R"},
                    {"id": "y2", "cx": 15, "cy": 7, "depth": 1, "label": "Right 1"},
                    {"id": "y3", "cx": 17, "cy": 7, "depth": 1, "label": "Right 2"},
                ],
            },
        ],
        "gobos": [
            {
                "id": "g8-plume",
                "name": "White Plume",
                "rows": [
                    "..#",
                    ".##",
                    "##.",
                ],
            },
            {
                "id": "g8-balcony",
                "name": "Roxane's Grill",
                "rows": [
                    "###",
                    "#.#",
                    "###",
                ],
            },
            {
                "id": "g8-rapier",
                "name": "Cadet's Foil",
                "rows": [
                    ".#.",
                    ".#.",
                    "###",
                ],
            },
        ],
        "gels": [
            {"id": "gel8-b", "name": "Cobalt Gel", "color": COLOR_BLUE},
            {"id": "gel8-g", "name": "Mint Gel", "color": COLOR_GREEN},
            {"id": "gel8-r", "name": "Claret Gel", "color": COLOR_RED},
        ],
        "initialState": [
            {"stopIndex": 0, "on": True, "slots": [None], "gels": [None]},
            {"stopIndex": 0, "on": True, "slots": [None], "gels": [None]},
            {"stopIndex": 3, "on": True, "slots": [None], "gels": [None]},
        ],
        "solution": [
            {
                "stopIndex": 1,  # cx=9, cy=7 -> Magenta & Blue = Blue
                "on": True,
                "slots": [{"goboId": "g8-plume", "rot": 0, "flip": False}],
                "gels": ["gel8-b"],
            },
            {
                "stopIndex": 1,  # cx=11, cy=9 -> Cyan & Green = Green
                "on": True,
                "slots": [{"goboId": "g8-balcony", "rot": 0, "flip": False}],
                "gels": ["gel8-g"],
            },
            {
                "stopIndex": 1,  # cx=13, cy=7 -> Yellow & Red = Red
                "on": True,
                "slots": [{"goboId": "g8-rapier", "rot": 2, "flip": False}],
                "gels": ["gel8-r"],
            },
        ],
    },
    # ------------------------------------------------------------------
    # CUE 9: THE NUTCRACKER — Land of Sweets
    # Intro to 2-Slot Multi-Gel Stacking!
    # Two White lamps, 2 gel slots each, ONLY CMY gels (Yellow, Magenta, Cyan).
    # White & Yellow & Magenta = Red! White & Yellow & Cyan = Green!
    # ------------------------------------------------------------------
    {
        "id": "cue-9-nutcracker",
        "cueNumber": 9,
        "act": "Act II",
        "playTitle": "The Nutcracker",
        "sceneTitle": "Land of Sweets",
        "subtitle": "Act II, Scene III — Subtractive Sugarplum Magic",
        "briefing": (
            "No Red or Green gels in the folio—only Yellow, Magenta, and Cyan! "
            "Stack two gels in a single White spotlight to subtract down to pure "
            "Red (Yellow + Magenta) and pure Green (Yellow + Cyan)."
        ),
        "backdrop": "static/assets/backdrops/cue9_nutcracker.jpg",
        "music": "static/assets/audio/cue9_nutcracker.wav",
        "themeAccent": "#f43f5e",
        "propsTheme": "nutcracker",
        "parMoves": 10,
        "lamps": [
            {
                "id": "lamp-w1",
                "name": "Sugarplum White L",
                "baseColor": COLOR_WHITE,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 1,
                "gelSlots": 2,
                "lane": 0,
                "railType": "horizontal",
                "stops": [
                    {"id": "l0", "cx": 8, "cy": 8, "depth": 1, "label": "West"},
                    {"id": "l1", "cx": 10, "cy": 8, "depth": 1, "label": "Mid-W"},
                    {"id": "l2", "cx": 12, "cy": 8, "depth": 1, "label": "Center"},
                    {"id": "l3", "cx": 14, "cy": 8, "depth": 1, "label": "Mid-E"},
                ],
            },
            {
                "id": "lamp-w2",
                "name": "Evergreen White R",
                "baseColor": COLOR_WHITE,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 1,
                "gelSlots": 2,
                "lane": 1,
                "railType": "horizontal",
                "stops": [
                    {"id": "r0", "cx": 10, "cy": 8, "depth": 1, "label": "Mid-W"},
                    {"id": "r1", "cx": 12, "cy": 8, "depth": 1, "label": "Center"},
                    {"id": "r2", "cx": 14, "cy": 8, "depth": 1, "label": "Mid-E"},
                    {"id": "r3", "cx": 16, "cy": 8, "depth": 1, "label": "East"},
                ],
            },
        ],
        "gobos": [
            {
                "id": "g9-cane",
                "name": "Candy Arch",
                "rows": [
                    ".##.",
                    "#..#",
                    "#.##",
                    "#..#",
                ],
            },
            {
                "id": "g9-pine",
                "name": "Frosted Pine",
                "rows": [
                    ".##.",
                    "####",
                    ".##.",
                    "####",
                ],
            },
        ],
        "gels": [
            {"id": "gel9-y1", "name": "Buttercup Yellow", "color": COLOR_YELLOW},
            {"id": "gel9-m", "name": "Plum Magenta", "color": COLOR_MAGENTA},
            {"id": "gel9-y2", "name": "Gold Yellow", "color": COLOR_YELLOW},
            {"id": "gel9-c", "name": "Frost Cyan", "color": COLOR_CYAN},
        ],
        "initialState": [
            {"stopIndex": 0, "on": True, "slots": [None], "gels": [None, None]},
            {"stopIndex": 3, "on": True, "slots": [None], "gels": [None, None]},
        ],
        "solution": [
            {
                "stopIndex": 1,  # cx=10, cy=8 -> White & Y & M = Red
                "on": True,
                "slots": [{"goboId": "g9-cane", "rot": 0, "flip": False}],
                "gels": ["gel9-y1", "gel9-m"],
            },
            {
                "stopIndex": 2,  # cx=14, cy=8 -> White & Y & C = Green
                "on": True,
                "slots": [{"goboId": "g9-pine", "rot": 0, "flip": False}],
                "gels": ["gel9-y2", "gel9-c"],
            },
        ],
    },
    # ------------------------------------------------------------------
    # CUE 10: FAUST — The Alchemist's Study
    # Combines 2-Slot Multi-Gel Stacking AND 2-Slot Gobo Stacking!
    # 2 White lamps (4x4, 2 gobo slots + 2 gel slots each).
    # ------------------------------------------------------------------
    {
        "id": "cue-10-faust",
        "cueNumber": 10,
        "act": "Act II",
        "playTitle": "Faust",
        "sceneTitle": "The Alchemist's Study",
        "subtitle": "Act II, Scene IV — Transmutation of Light",
        "briefing": (
            "Alchemical mastery: combine 2-slot gobo stacking with 2-slot CMY "
            "gel transmutation to summon pure Blue (Cyan + Magenta) and pure "
            "Red (Yellow + Magenta) beams over the vaulted study."
        ),
        "backdrop": "static/assets/backdrops/cue10_faust.jpg",
        "music": "static/assets/audio/cue10_faust.wav",
        "themeAccent": "#a855f7",
        "propsTheme": "faust",
        "parMoves": 12,
        "lamps": [
            {
                "id": "lamp-a",
                "name": "Alembic White L",
                "baseColor": COLOR_WHITE,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 2,
                "gelSlots": 2,
                "lane": 0,
                "railType": "horizontal",
                "stops": [
                    {"id": "a0", "cx": 8, "cy": 8, "depth": 1, "label": "West"},
                    {"id": "a1", "cx": 10, "cy": 8, "depth": 1, "label": "Mid-W"},
                    {"id": "a2", "cx": 12, "cy": 8, "depth": 1, "label": "Center"},
                    {"id": "a3", "cx": 14, "cy": 8, "depth": 1, "label": "Mid-E"},
                    {"id": "a4", "cx": 16, "cy": 8, "depth": 1, "label": "East"},
                ],
            },
            {
                "id": "lamp-b",
                "name": "Astrolabe White R",
                "baseColor": COLOR_WHITE,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 2,
                "gelSlots": 2,
                "lane": 1,
                "railType": "horizontal",
                "stops": [
                    {"id": "b0", "cx": 8, "cy": 8, "depth": 1, "label": "West"},
                    {"id": "b1", "cx": 10, "cy": 8, "depth": 1, "label": "Mid-W"},
                    {"id": "b2", "cx": 12, "cy": 8, "depth": 1, "label": "Center"},
                    {"id": "b3", "cx": 14, "cy": 8, "depth": 1, "label": "Mid-E"},
                    {"id": "b4", "cx": 16, "cy": 8, "depth": 1, "label": "East"},
                ],
            },
        ],
        "gobos": [
            {
                "id": "g10-ring",
                "name": "Sigil Ring",
                "rows": [
                    ".##.",
                    "####",
                    "####",
                    ".##.",
                ],
            },
            {
                "id": "g10-cross",
                "name": "Alchemical Cross",
                "rows": [
                    ".##.",
                    "####",
                    ".##.",
                    "#..#",
                ],
            },
            {
                "id": "g10-vault",
                "name": "Gothic Vault",
                "rows": [
                    "####",
                    "#.##",
                    "##.#",
                    "####",
                ],
            },
            {
                "id": "g10-flask",
                "name": "Retort Glass",
                "rows": [
                    ".##.",
                    "####",
                    "#..#",
                    "####",
                ],
            },
        ],
        "gels": [
            {"id": "gel10-c", "name": "Ether Cyan", "color": COLOR_CYAN},
            {"id": "gel10-m1", "name": "Elixir Magenta", "color": COLOR_MAGENTA},
            {"id": "gel10-y", "name": "Sulfur Yellow", "color": COLOR_YELLOW},
            {"id": "gel10-m2", "name": "Arcane Magenta", "color": COLOR_MAGENTA},
        ],
        "initialState": [
            {"stopIndex": 0, "on": True, "slots": [None, None], "gels": [None, None]},
            {"stopIndex": 4, "on": True, "slots": [None, None], "gels": [None, None]},
        ],
        "solution": [
            {
                "stopIndex": 1,  # cx=10 -> Blue (C & M)
                "on": True,
                "slots": [
                    {"goboId": "g10-ring", "rot": 0, "flip": False},
                    {"goboId": "g10-cross", "rot": 0, "flip": False},
                ],
                "gels": ["gel10-c", "gel10-m1"],
            },
            {
                "stopIndex": 3,  # cx=14 -> Red (Y & M)
                "on": True,
                "slots": [
                    {"goboId": "g10-vault", "rot": 0, "flip": False},
                    {"goboId": "g10-flask", "rot": 0, "flip": False},
                ],
                "gels": ["gel10-y", "gel10-m2"],
            },
        ],
    },
    # ------------------------------------------------------------------
    # CUE 11: SWAN LAKE — Moonlit Lake
    # Full 3x3 Combination Gantry Rails + Multi-Gel Stacking + 0.5x/1x/2x Zoom!
    # ------------------------------------------------------------------
    {
        "id": "cue-11-swan-lake",
        "cueNumber": 11,
        "act": "Act II",
        "playTitle": "Swan Lake",
        "sceneTitle": "Moonlit Lake",
        "subtitle": "Act II, Scene V — Gantries Over the Water",
        "briefing": (
            "Pilot full 2D combination gantry rails across both width and depth "
            "(0.5×, 1×, 2×) while filtering White spotlights into moonlit Blue, "
            "willow Green, and a golden Swan Crown."
        ),
        "backdrop": "static/assets/backdrops/cue11_swan_lake.jpg",
        "music": "static/assets/audio/cue11_swan_lake.wav",
        "themeAccent": "#38bdf8",
        "propsTheme": "swanlake",
        "parMoves": 14,
        "lamps": [
            {
                "id": "lamp-lake",
                "name": "Lake Gantry L",
                "baseColor": COLOR_WHITE,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 1,
                "gelSlots": 2,
                "lane": 0,
                "railType": "grid",
                "stops": [
                    {"id": "l-w-0", "cx": 10, "cy": 8, "depth": 0, "label": "W · 0.5×"},
                    {"id": "l-c-0", "cx": 12, "cy": 8, "depth": 0, "label": "C · 0.5×"},
                    {"id": "l-e-0", "cx": 14, "cy": 8, "depth": 0, "label": "E · 0.5×"},
                    {"id": "l-w-1", "cx": 10, "cy": 8, "depth": 1, "label": "W · 1×"},
                    {"id": "l-c-1", "cx": 12, "cy": 8, "depth": 1, "label": "C · 1×"},
                    {"id": "l-e-1", "cx": 14, "cy": 8, "depth": 1, "label": "E · 1×"},
                    {"id": "l-w-2", "cx": 10, "cy": 8, "depth": 2, "label": "W · 2×"},
                    {"id": "l-c-2", "cx": 12, "cy": 8, "depth": 2, "label": "C · 2×"},
                    {"id": "l-e-2", "cx": 14, "cy": 8, "depth": 2, "label": "E · 2×"},
                ],
            },
            {
                "id": "lamp-wing",
                "name": "Willow Gantry C",
                "baseColor": COLOR_WHITE,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 1,
                "gelSlots": 2,
                "lane": 1,
                "railType": "grid",
                "stops": [
                    {"id": "w-w-0", "cx": 10, "cy": 8, "depth": 0, "label": "W · 0.5×"},
                    {"id": "w-c-0", "cx": 12, "cy": 8, "depth": 0, "label": "C · 0.5×"},
                    {"id": "w-e-0", "cx": 14, "cy": 8, "depth": 0, "label": "E · 0.5×"},
                    {"id": "w-w-1", "cx": 10, "cy": 8, "depth": 1, "label": "W · 1×"},
                    {"id": "w-c-1", "cx": 12, "cy": 8, "depth": 1, "label": "C · 1×"},
                    {"id": "w-e-1", "cx": 14, "cy": 8, "depth": 1, "label": "E · 1×"},
                ],
            },
            {
                "id": "lamp-crown",
                "name": "Swan Crown R",
                "baseColor": COLOR_WHITE,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 1,
                "gelSlots": 1,
                "lane": 2,
                "railType": "grid",
                "stops": [
                    {"id": "c-w-0", "cx": 10, "cy": 8, "depth": 0, "label": "W · 0.5×"},
                    {"id": "c-c-0", "cx": 12, "cy": 8, "depth": 0, "label": "C · 0.5×"},
                    {"id": "c-e-0", "cx": 14, "cy": 8, "depth": 0, "label": "E · 0.5×"},
                    {"id": "c-c-1", "cx": 12, "cy": 8, "depth": 1, "label": "C · 1×"},
                ],
            },
        ],
        "gobos": [
            {
                "id": "g11-ripples",
                "name": "Lake Ripples",
                "rows": [
                    "#..#",
                    "#..#",
                    "####",
                    "#..#",
                ],
            },
            {
                "id": "g11-wings",
                "name": "Swan Wings",
                "rows": [
                    "#..#",
                    "##.#",
                    "####",
                    ".##.",
                ],
            },
            {
                "id": "g11-crown",
                "name": "Odette Crown",
                "rows": [
                    "#..#",
                    "####",
                    ".##.",
                    ".##.",
                ],
            },
        ],
        "gels": [
            {"id": "gel11-c1", "name": "Moon Cyan", "color": COLOR_CYAN},
            {"id": "gel11-m", "name": "Nocturne Magenta", "color": COLOR_MAGENTA},
            {"id": "gel11-y1", "name": "Reed Yellow", "color": COLOR_YELLOW},
            {"id": "gel11-c2", "name": "Lake Cyan", "color": COLOR_CYAN},
            {"id": "gel11-y2", "name": "Crown Gold", "color": COLOR_YELLOW},
        ],
        "initialState": [
            {"stopIndex": 4, "on": True, "slots": [None], "gels": [None, None]},
            {"stopIndex": 0, "on": True, "slots": [None], "gels": [None, None]},
            {"stopIndex": 3, "on": True, "slots": [None], "gels": [None]},
        ],
        "solution": [
            {
                "stopIndex": 7,  # C · 2x -> Blue (C & M)
                "on": True,
                "slots": [{"goboId": "g11-ripples", "rot": 0, "flip": False}],
                "gels": ["gel11-c1", "gel11-m"],
            },
            {
                "stopIndex": 5,  # E · 1x -> Green (Y & C)
                "on": True,
                "slots": [{"goboId": "g11-wings", "rot": 0, "flip": False}],
                "gels": ["gel11-y1", "gel11-c2"],
            },
            {
                "stopIndex": 1,  # C · 0.5x -> Yellow (Y) -> overlaps Blue into White!
                "on": True,
                "slots": [{"goboId": "g11-crown", "rot": 0, "flip": False}],
                "gels": ["gel11-y2"],
            },
        ],
    },
    # ------------------------------------------------------------------
    # CUE 12: OTHELLO — Venetian Grand Canal (Act II Grand Finale!)
    # 3 White lamps, 2 gobo slots + 2 gel slots each, Combination Gantries,
    # 6 CMY gels (2Y, 2M, 2C -> build R, G, and B subtractively!),
    # 5 gobos, and all 3 depth tiers (0.5x, 1x, 2x)!
    # ------------------------------------------------------------------
    {
        "id": "cue-12-othello",
        "cueNumber": 12,
        "act": "Act II",
        "playTitle": "Othello",
        "sceneTitle": "Venetian Grand Canal",
        "subtitle": "Act II Finale — Master of Gobo & Gel",
        "briefing": (
            "The grand finale: three pure White lamps, six CMY gels, stacked "
            "gobos, and three combination gantries. Sculpt Red, Green, and Blue "
            "subtractively to illuminate Venice across 0.5×, 1×, and 2× depth."
        ),
        "backdrop": "static/assets/backdrops/cue12_othello.jpg",
        "music": "static/assets/audio/cue12_othello.wav",
        "themeAccent": "#f59e0b",
        "propsTheme": "venice",
        "parMoves": 18,
        "lamps": [
            {
                "id": "lamp-palazzo",
                "name": "Palazzo Gantry L",
                "baseColor": COLOR_WHITE,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 2,
                "gelSlots": 2,
                "lane": 0,
                "railType": "grid",
                "stops": [
                    {"id": "p-w-1", "cx": 10, "cy": 8, "depth": 1, "label": "W · 1×"},
                    {"id": "p-c-1", "cx": 12, "cy": 8, "depth": 1, "label": "C · 1×"},
                    {"id": "p-e-1", "cx": 14, "cy": 8, "depth": 1, "label": "E · 1×"},
                    {"id": "p-w-2", "cx": 10, "cy": 8, "depth": 2, "label": "W · 2×"},
                    {"id": "p-c-2", "cx": 12, "cy": 8, "depth": 2, "label": "C · 2×"},
                    {"id": "p-e-2", "cx": 14, "cy": 8, "depth": 2, "label": "E · 2×"},
                ],
            },
            {
                "id": "lamp-bridge",
                "name": "Rialto Gantry C",
                "baseColor": COLOR_WHITE,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 2,
                "gelSlots": 2,
                "lane": 1,
                "railType": "grid",
                "stops": [
                    {"id": "r-w-0", "cx": 10, "cy": 8, "depth": 0, "label": "W · 0.5×"},
                    {"id": "r-c-0", "cx": 12, "cy": 8, "depth": 0, "label": "C · 0.5×"},
                    {"id": "r-e-0", "cx": 14, "cy": 8, "depth": 0, "label": "E · 0.5×"},
                    {"id": "r-w-1", "cx": 10, "cy": 8, "depth": 1, "label": "W · 1×"},
                    {"id": "r-c-1", "cx": 12, "cy": 8, "depth": 1, "label": "C · 1×"},
                    {"id": "r-e-1", "cx": 14, "cy": 8, "depth": 1, "label": "E · 1×"},
                ],
            },
            {
                "id": "lamp-gondola",
                "name": "Canal Gantry R",
                "baseColor": COLOR_WHITE,
                "fixedGels": [],
                "goboSize": 4,
                "goboSlots": 2,
                "gelSlots": 2,
                "lane": 2,
                "railType": "grid",
                "stops": [
                    {"id": "g-w-0", "cx": 10, "cy": 8, "depth": 0, "label": "W · 0.5×"},
                    {"id": "g-c-0", "cx": 12, "cy": 8, "depth": 0, "label": "C · 0.5×"},
                    {"id": "g-e-0", "cx": 14, "cy": 8, "depth": 0, "label": "E · 0.5×"},
                    {"id": "g-w-1", "cx": 10, "cy": 8, "depth": 1, "label": "W · 1×"},
                    {"id": "g-c-1", "cx": 12, "cy": 8, "depth": 1, "label": "C · 1×"},
                    {"id": "g-e-1", "cx": 14, "cy": 8, "depth": 1, "label": "E · 1×"},
                ],
            },
        ],
        "gobos": [
            {
                "id": "g12-ogee",
                "name": "Ogee Arch",
                "rows": [
                    "####",
                    "####",
                    "#..#",
                    "####",
                ],
            },
            {
                "id": "g12-colonnade",
                "name": "Palazzo Pillars",
                "rows": [
                    "#..#",
                    "####",
                    "####",
                    "####",
                ],
            },
            {
                "id": "g12-rialto",
                "name": "Rialto Span",
                "rows": [
                    ".##.",
                    "####",
                    "####",
                    "#..#",
                ],
            },
            {
                "id": "g12-crest",
                "name": "Lion Crest",
                "rows": [
                    "####",
                    ".##.",
                    "####",
                    ".##.",
                ],
            },
            {
                "id": "g12-lantern",
                "name": "Gondola Lantern",
                "rows": [
                    ".##.",
                    "####",
                    "#.##",
                    ".##.",
                ],
            },
        ],
        "gels": [
            {"id": "gel12-y1", "name": "Doge Yellow", "color": COLOR_YELLOW},
            {"id": "gel12-m1", "name": "Venetian Magenta", "color": COLOR_MAGENTA},
            {"id": "gel12-y2", "name": "Amber Yellow", "color": COLOR_YELLOW},
            {"id": "gel12-c1", "name": "Lagoon Cyan", "color": COLOR_CYAN},
            {"id": "gel12-c2", "name": "Adriatic Cyan", "color": COLOR_CYAN},
            {"id": "gel12-m2", "name": "Velvet Magenta", "color": COLOR_MAGENTA},
        ],
        "initialState": [
            {"stopIndex": 1, "on": True, "slots": [None, None], "gels": [None, None]},
            {"stopIndex": 3, "on": True, "slots": [None, None], "gels": [None, None]},
            {"stopIndex": 5, "on": True, "slots": [None, None], "gels": [None, None]},
        ],
        "solution": [
            {
                "stopIndex": 4,  # C · 2x -> Red (Y & M)
                "on": True,
                "slots": [
                    {"goboId": "g12-ogee", "rot": 0, "flip": False},
                    {"goboId": "g12-colonnade", "rot": 0, "flip": False},
                ],
                "gels": ["gel12-y1", "gel12-m1"],
            },
            {
                "stopIndex": 4,  # C · 1x -> Green (Y & C)
                "on": True,
                "slots": [
                    {"goboId": "g12-rialto", "rot": 0, "flip": False},
                    {"goboId": "g12-crest", "rot": 0, "flip": False},
                ],
                "gels": ["gel12-y2", "gel12-c1"],
            },
            {
                "stopIndex": 1,  # C · 0.5x -> Blue (C & M)
                "on": True,
                "slots": [{"goboId": "g12-lantern", "rot": 0, "flip": False}, None],
                "gels": ["gel12-c2", "gel12-m2"],
            },
        ],
    },
]

LEVELS: list[dict[str, Any]] = [_build_level(raw) for raw in RAW_LEVELS]


def get_public_levels() -> list[dict[str, Any]]:
    """Return levels without leaking canonical solutions or tray order to the browser."""
    public = []
    for lv in LEVELS:
        copy = {k: v for k, v in lv.items() if k != "_solution"}
        gobos = list(lv["gobos"])
        random.shuffle(gobos)
        copy["gobos"] = gobos
        gels = list(lv.get("gels", []))
        random.shuffle(gels)
        copy["gels"] = gels
        public.append(copy)
    return public


def verify_all_levels() -> list[str]:
    """Validate every cue's canonical solution, inventory rules, gels, and non-triviality."""
    report: list[str] = []
    for lv in LEVELS:
        sol = lv["_solution"]
        target = lv["target"]
        init_proj = project_state(lv, lv["initialState"])
        sol_proj = project_state(lv, sol)

        assert sol_proj == target, f"{lv['id']}: solution projection mismatch"
        assert init_proj != target, f"{lv['id']}: initial state already solves the cue!"

        # Check unique gobo & gel inventory usage, valid stops & non-empty contribution
        used_gobos: set[str] = set()
        used_gels: set[str] = set()
        valid_gobo_ids = {g["id"] for g in lv["gobos"]}
        valid_gel_ids = {g["id"] for g in lv.get("gels", [])}
        for idx, (lamp_def, st) in enumerate(zip(lv["lamps"], sol)):
            assert 0 <= st["stopIndex"] < len(lamp_def["stops"]), (
                f"{lv['id']} lamp {idx}: invalid stopIndex"
            )
            assert len(st["slots"]) <= lamp_def["goboSlots"], (
                f"{lv['id']} lamp {idx}: exceeds goboSlots"
            )
            assert len(st.get("gels", [])) <= lamp_def.get("gelSlots", 0), (
                f"{lv['id']} lamp {idx}: exceeds gelSlots"
            )
            for slot in st["slots"]:
                if slot is None:
                    continue
                gid = slot["goboId"]
                assert gid in valid_gobo_ids, f"{lv['id']}: unknown gobo {gid}"
                assert gid not in used_gobos, f"{lv['id']}: duplicate gobo {gid}"
                used_gobos.add(gid)

            for gel_id in st.get("gels", []):
                if gel_id is None:
                    continue
                assert gel_id in valid_gel_ids, f"{lv['id']}: unknown gel {gel_id}"
                assert gel_id not in used_gels, f"{lv['id']}: duplicate gel {gel_id}"
                used_gels.add(gel_id)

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

            # Verify lamps that use gels genuinely require gel filtering
            if any(g is not None for g in st.get("gels", [])):
                alt_nogel = [dict(s) for s in sol]
                alt_nogel[idx] = {**sol[idx], "gels": [None] * lamp_def.get("gelSlots", 0)}
                assert project_state(lv, alt_nogel) != target, (
                    f"{lv['id']}: lamp {lamp_def['id']} doesn't actually need its gel(s)!"
                )

        colors_present = sorted({c for row in target for c in row if c != 0})
        lit_cells = sum(1 for row in target for c in row if c != 0)
        gel_info = f", used {len(used_gels)}/{len(valid_gel_ids)} gels" if valid_gel_ids else ""
        report.append(
            f"Cue {lv['cueNumber']} ({lv['act']} · {lv['playTitle']}): OK — "
            f"{lit_cells} lit sub-cells, colors={colors_present}, "
            f"used {len(used_gobos)}/{len(lv['gobos'])} gobos{gel_info}"
        )
    return report


if __name__ == "__main__":
    for line in verify_all_levels():
        print(line)
