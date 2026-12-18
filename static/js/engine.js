/**
 * Core optics engine for Gobo & Gel.
 * Mirrors levels.py 1-to-1:
 *  - Internal grid: 24x16 sub-cells (rendered as 12x8 major cells).
 *  - Depth stops: 0 -> scale 1 (0.5x), 1 -> scale 2 (1x), 2 -> scale 4 (2x).
 *  - Gels stacked on a lamp: subtractive RGB bitwise AND (baseColor & gel1 & gel2 ...).
 *  - Gobos stacked on a lamp: spatial bitwise AND.
 *  - Beams overlapping on the cyclorama: additive RGB bitwise OR.
 */

export const GRID_W = 24;
export const GRID_H = 16;
export const MAJOR_W = 12;
export const MAJOR_H = 8;

export const COLOR_NAMES = {
  0: "Unlit",
  1: "Red",
  2: "Green",
  3: "Yellow",
  4: "Blue",
  5: "Magenta",
  6: "Cyan",
  7: "White",
};

// Vivid projected stage light RGB (used for additive beams & lit cells)
export const LIGHT_HEX = {
  0: "#000000",
  1: "#ff3346",
  2: "#34e842",
  3: "#ffe230",
  4: "#3874ff",
  5: "#f03cff",
  6: "#14e6ff",
  7: "#ffffff",
};

// Dim dark-tinted underpainting on the cyclorama (normal stage view)
// Pure zero-blue Green vs icy sky-aqua Cyan for instant visual distinction
export const TARGET_DIM_RGB = {
  0: null,
  1: [92, 14, 18],     // Red: deep crimson
  2: [24, 86, 10],     // Green: pure leaf green (near-zero blue!)
  3: [98, 84, 8],      // Yellow: warm gold
  4: [18, 36, 110],    // Blue: deep royal cobalt
  5: [92, 16, 98],     // Magenta: vivid plum-magenta
  6: [6, 82, 106],     // Cyan: icy sky-cyan
  7: [86, 88, 94],     // White: neutral pearl grey
};

// Brightened target underpainting when theater Work Lights (Space) are ON
export const TARGET_WORKLIGHT_RGB = {
  0: null,
  1: [198, 30, 38],    // Red
  2: [52, 184, 22],    // Green: unmistakably leaf-green
  3: [214, 186, 20],   // Yellow
  4: [46, 80, 232],    // Blue: deep cobalt
  5: [198, 38, 212],   // Magenta
  6: [14, 184, 232],   // Cyan: bright icy aqua-cyan
  7: [192, 196, 204],  // White
};

export const DEPTH_LABELS = ["Upstage 0.5×", "Midstage 1×", "Downstage 2×"];
export const DEPTH_SHORT = ["0.5×", "1×", "2×"];

/**
 * Canonical D4 transform: rotate CW `rot` times (0..3), then optionally flip H.
 */
export function transformPattern(grid, rot = 0, flip = false) {
  const n = grid.length;
  let out = grid.map((row) => row.slice());
  const turns = ((rot % 4) + 4) % 4;
  for (let t = 0; t < turns; t++) {
    const next = Array.from({ length: n }, () => Array(n).fill(0));
    for (let r = 0; r < n; r++) {
      for (let c = 0; c < n; c++) {
        next[r][c] = out[n - 1 - c][r];
      }
    }
    out = next;
  }
  if (flip) {
    out = out.map((row) => row.slice().reverse());
  }
  return out;
}

/** Screen-space Rotate 90° CW on canonical (rot, flip). */
export function applyRotateCW(placed) {
  return {
    ...placed,
    rot: (placed.rot + (placed.flip ? 3 : 1)) % 4,
  };
}

/** Screen-space Flip Horizontal on canonical (rot, flip). */
export function applyFlipH(placed) {
  return {
    ...placed,
    flip: !placed.flip,
  };
}

/** Screen-space Flip Vertical on canonical (rot, flip). */
export function applyFlipV(placed) {
  return {
    ...placed,
    rot: (placed.rot + 2) % 4,
    flip: !placed.flip,
  };
}

/** Subtractive multi-gel color filtering: baseColor & gel1 & gel2 & ... */
export function computeLampColor(lampDef, lampState, gelMap) {
  let c = lampDef.baseColor & 7;
  if (lampDef.fixedGels) {
    for (const g of lampDef.fixedGels) {
      c &= g & 7;
    }
  }
  if (lampState.gels) {
    for (const gelId of lampState.gels) {
      if (gelId && gelMap[gelId] !== undefined) {
        c &= gelMap[gelId] & 7;
      }
    }
  }
  return c;
}

/**
 * Compute per-lamp projection metadata AND the full 24x16 combined RGB grid.
 */
export function evaluateStage(level, lampStates) {
  const grid = Array.from({ length: GRID_H }, () => Array(GRID_W).fill(0));
  const goboMap = {};
  for (const g of level.gobos) goboMap[g.id] = g.pattern;
  const gelMap = {};
  for (const g of level.gels || []) gelMap[g.id] = g.color;

  const lampProjections = [];

  for (let i = 0; i < level.lamps.length; i++) {
    const lampDef = level.lamps[i];
    const st = lampStates[i];
    const stop = lampDef.stops[st.stopIndex];
    const size = lampDef.goboSize;
    const scale = 1 << stop.depth; // 1, 2, or 4 sub-cells per gobo pixel
    const projW = size * scale;
    const projH = size * scale;
    const x0 = stop.cx - Math.floor(projW / 2);
    const y0 = stop.cy - Math.floor(projH / 2);
    const color = computeLampColor(lampDef, st, gelMap);

    // Combine stacked gobos via spatial AND (empty slots = open beam)
    const mask = Array.from({ length: size }, () => Array(size).fill(1));
    for (const placed of st.slots) {
      if (!placed) continue;
      const pat = goboMap[placed.goboId];
      if (!pat) continue;
      const tpat = transformPattern(pat, placed.rot || 0, !!placed.flip);
      for (let r = 0; r < size; r++) {
        for (let c = 0; c < size; c++) {
          mask[r][c] &= tpat[r][c];
        }
      }
    }

    const active = !!st.on && color > 0;
    if (active) {
      for (let r = 0; r < size; r++) {
        for (let c = 0; c < size; c++) {
          if (!mask[r][c]) continue;
          for (let dy = 0; dy < scale; dy++) {
            const yy = y0 + r * scale + dy;
            if (yy < 0 || yy >= GRID_H) continue;
            for (let dx = 0; dx < scale; dx++) {
              const xx = x0 + c * scale + dx;
              if (xx >= 0 && xx < GRID_W) {
                grid[yy][xx] |= color;
              }
            }
          }
        }
      }
    }

    lampProjections.push({
      lampIndex: i,
      color,
      active,
      stop,
      size,
      scale,
      x0,
      y0,
      projW,
      projH,
      mask,
    });
  }

  let solved = true;
  const target = level.target;
  for (let y = 0; y < GRID_H && solved; y++) {
    for (let x = 0; x < GRID_W; x++) {
      if (grid[y][x] !== target[y][x]) {
        solved = false;
        break;
      }
    }
  }

  return { grid, lampProjections, solved };
}

export function cloneLampStates(states) {
  return states.map((s) => ({
    stopIndex: s.stopIndex,
    on: s.on,
    slots: s.slots.map((sl) => (sl ? { ...sl } : null)),
    gels: (s.gels || []).slice(),
  }));
}
