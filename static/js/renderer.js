/**
 * 2.5D Theater Stage Canvas Renderer for Gobo & Gel.
 *
 * Logical stage canvas: 1200 x 670 (HiDPI scaled).
 * Features:
 *  - Bespoke painted play backdrop + translucent 12x8 cyclorama (fades away cleanly on solve!)
 *  - Rich warm parquet theater stage floor + play-themed silhouetted side stage props (flats)
 *  - Pre-set brass battens pushed lower toward the apron for dramatic beam throw,
 *    including mechanical Combination Gantry Rails (horizontal bridge gliding on vertical depth rails)
 *  - Realistic multi-fold crimson velvet curtains with golden braided tie-back ropes & tassels
 *  - Animated Curtain Open (on start) and Close -> Open transitions between cues
 */

import {
  GRID_W,
  GRID_H,
  MAJOR_W,
  MAJOR_H,
  LIGHT_HEX,
  TARGET_DIM_RGB,
  TARGET_WORKLIGHT_RGB,
  DEPTH_SHORT,
} from "./engine.js";

export const STAGE_W = 1200;
export const STAGE_H = 670;

// Cyclorama 12x8 major grid (24x16 sub-cells): exact 3:2 ratio, raised cleanly for generous beam space
export const CYC = {
  x: 312,
  y: 34,
  w: 576,
  h: 384,
  subW: 576 / GRID_W, // 24 px
  subH: 384 / GRID_H, // 24 px
  majW: 576 / MAJOR_W, // 48 px
  majH: 384 / MAJOR_H, // 48 px
};

const FLOOR_TOP = 434;

const LIGHT_RGB_VEC = {
  0: [0, 0, 0],
  1: [255, 48, 68],
  2: [48, 234, 62],
  3: [255, 226, 48],
  4: [54, 114, 255],
  5: [242, 60, 255],
  6: [20, 232, 255],
  7: [255, 255, 255],
};

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function easeInOutCubic(t) {
  const c = Math.max(0, Math.min(1, t));
  return c < 0.5 ? 4 * c * c * c : 1 - Math.pow(-2 * c + 2, 3) / 2;
}

export class TheaterRenderer {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);

    // Offscreen additive light buffer for crisp RGB bloom on the cyclorama
    this.lightCanvas = document.createElement("canvas");
    this.lightCanvas.width = CYC.w;
    this.lightCanvas.height = CYC.h;
    this.lightCtx = this.lightCanvas.getContext("2d");

    // Pre-rendered warm theater parquet floor texture (fast 60fps drawing)
    this.parquetCanvas = this._buildParquetFloorTexture();

    this.backdropCache = new Map();
    this.lampVisualPos = []; // Animated { x, y, scale, depthY } per lamp
    this.workLightBlend = 0; // 0 = stage lights, 1 = work lights
    this.curtainGlow = 0; // 0 -> 1 on solve (fades out grid & unlit playfield)

    // Animated stage curtain state: 0 = fully open (wings), 1 = fully closed (center)
    this.curtainClosed = 1.0;
    this.curtainAnim = null; // { from, to, elapsed, duration, delay, onDone }

    // Dust motes drifting through the theater air
    this.dust = Array.from({ length: 56 }, (_, i) => ({
      x: 130 + ((i * 197) % 940),
      y: 42 + ((i * 131) % 580),
      r: 0.9 + (i % 4) * 0.45,
      vx: ((i % 7) - 3) * 2.1,
      vy: -3.4 - (i % 5) * 1.3,
      phase: i * 0.7,
    }));

    this.celebrationParticles = [];
    this.hoveredHit = null;
    this._resizeCanvas();
  }

  _resizeCanvas() {
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.canvas.width = Math.round(STAGE_W * this.dpr);
    this.canvas.height = Math.round(STAGE_H * this.dpr);
  }

  /** Pre-render a realistic 2.5D perspective theater parquet stage floor. */
  _buildParquetFloorTexture() {
    const c = document.createElement("canvas");
    c.width = STAGE_W;
    c.height = STAGE_H - FLOOR_TOP;
    const g = c.getContext("2d");
    const h = c.height;

    // Base warm mahogany/walnut varnish gradient
    const base = g.createLinearGradient(0, 0, 0, h);
    base.addColorStop(0, "#1d110d");
    base.addColorStop(0.25, "#331e15");
    base.addColorStop(0.7, "#2a1710");
    base.addColorStop(1, "#160b08");
    g.fillStyle = base;
    g.fillRect(0, 0, STAGE_W, h);

    // Perspective herringbone / parquet wood tiles receding to stage vanishing point
    const vpX = STAGE_W / 2;
    const vpY = -215; // relative to FLOOR_TOP
    const rows = 16;
    const cols = 22;

    const project = (u, v) => {
      // v in [0..1] maps depth exponentially for natural perspective foreshortening
      const y = Math.pow(v, 1.32) * h;
      const scale = (y - vpY) / (h - vpY);
      const x = vpX + u * (STAGE_W * 0.78) * scale;
      return { x, y };
    };

    for (let r = 0; r < rows; r++) {
      const v0 = r / rows;
      const v1 = (r + 1) / rows;
      for (let col = -cols / 2; col < cols / 2; col++) {
        const u0 = col / (cols / 2);
        const u1 = (col + 1) / (cols / 2);
        const p00 = project(u0, v0);
        const p10 = project(u1, v0);
        const p11 = project(u1, v1);
        const p01 = project(u0, v1);

        // Alternating parquet block orientation & warm tone variation
        const parity = ((r + col) % 2 + 2) % 2;
        const hash = Math.abs(Math.sin(r * 17.3 + col * 31.7));
        const depthShade = 0.42 + 0.58 * (v0 * 0.65 + 0.35);
        const rTone = Math.round((parity ? 68 : 54) * depthShade + hash * 12);
        const gTone = Math.round((parity ? 41 : 31) * depthShade + hash * 7);
        const bTone = Math.round((parity ? 26 : 20) * depthShade + hash * 4);

        g.fillStyle = `rgb(${rTone}, ${gTone}, ${bTone})`;
        g.beginPath();
        g.moveTo(p00.x, p00.y);
        g.lineTo(p10.x, p10.y);
        g.lineTo(p11.x, p11.y);
        g.lineTo(p01.x, p01.y);
        g.closePath();
        g.fill();

        // Inner parquet slat lines (alternating horizontal vs longitudinal grain!)
        g.strokeStyle = `rgba(12, 6, 4, ${0.34 * depthShade})`;
        g.lineWidth = 0.8;
        g.stroke();

        g.strokeStyle = `rgba(255, 205, 145, ${0.065 * depthShade})`;
        g.lineWidth = 0.7;
        g.beginPath();
        if (parity === 0) {
          // 2 longitudinal slats inside the parquet square
          const mTopX = (p00.x + p10.x) * 0.5;
          const mBotX = (p01.x + p11.x) * 0.5;
          g.moveTo(mTopX, p00.y);
          g.lineTo(mBotX, p01.y);
        } else {
          // Horizontal slat seam inside the alternating parquet square
          const mLeftX = (p00.x + p01.x) * 0.5;
          const mLeftY = (p00.y + p01.y) * 0.5;
          const mRightX = (p10.x + p11.x) * 0.5;
          const mRightY = (p10.y + p11.y) * 0.5;
          g.moveTo(mLeftX, mLeftY);
          g.lineTo(mRightX, mRightY);
        }
        g.stroke();
      }
    }

    // Warm varnished central stage sheen
    const sheen = g.createRadialGradient(STAGE_W / 2, h * 0.55, 20, STAGE_W / 2, h * 0.55, 520);
    sheen.addColorStop(0, "rgba(255, 206, 138, 0.14)");
    sheen.addColorStop(0.6, "rgba(255, 175, 95, 0.04)");
    sheen.addColorStop(1, "rgba(0, 0, 0, 0.45)");
    g.fillStyle = sheen;
    g.fillRect(0, 0, STAGE_W, h);

    // Backstage horizon lip shadow
    const lip = g.createLinearGradient(0, 0, 0, 22);
    lip.addColorStop(0, "rgba(0, 0, 0, 0.88)");
    lip.addColorStop(1, "rgba(0, 0, 0, 0)");
    g.fillStyle = lip;
    g.fillRect(0, 0, STAGE_W, 22);

    // Brass apron edge trim along bottom
    const apron = g.createLinearGradient(0, h - 8, 0, h);
    apron.addColorStop(0, "rgba(180, 132, 62, 0.25)");
    apron.addColorStop(0.4, "rgba(232, 188, 102, 0.48)");
    apron.addColorStop(1, "rgba(40, 22, 12, 0.9)");
    g.fillStyle = apron;
    g.fillRect(0, h - 7, STAGE_W, 7);

    return c;
  }

  preloadBackdrop(url) {
    if (!url || this.backdropCache.has(url)) return;
    const img = new Image();
    img.src = url;
    this.backdropCache.set(url, img);
  }

  /** Animate curtains to targetClosed (0 = open, 1 = closed). */
  animateCurtains(targetClosed, duration = 0.85, delay = 0, onDone = null) {
    this.curtainAnim = {
      from: this.curtainClosed,
      to: targetClosed,
      elapsed: 0,
      duration: Math.max(0.05, duration),
      delay,
      onDone,
    };
  }

  isCurtainBusy() {
    return !!this.curtainAnim;
  }

  resetForLevel(level, lampStates) {
    this.preloadBackdrop(level.backdrop);
    this.curtainGlow = 0;
    this.celebrationParticles = [];
    this.lampVisualPos = level.lamps.map((lamp, idx) => {
      const p = this.getStopStagePos(level, idx, lampStates[idx].stopIndex);
      return { x: p.x, y: p.y, scale: p.scale };
    });
  }

  triggerCelebration() {
    this.celebrationParticles = Array.from({ length: 78 }, () => ({
      x: CYC.x + Math.random() * CYC.w,
      y: CYC.y + CYC.h * (0.2 + Math.random() * 0.8),
      vx: (Math.random() - 0.5) * 74,
      vy: -55 - Math.random() * 115,
      size: 2.2 + Math.random() * 3.8,
      hue: 38 + Math.random() * 18,
      life: 1.0,
      decay: 0.2 + Math.random() * 0.25,
    }));
  }

  /**
   * Compute clean, non-overlapping 2.5D stage-floor coordinates for every rail stop.
   * Placed toward the lower stage apron (y ≈ 526..634) so there is generous theatrical
   * space between the spotlights and the cyclorama wall above.
   */
  getStopStagePos(level, lampIdx, stopIdx) {
    const lamp = level.lamps[lampIdx];
    const stop = lamp.stops[stopIdx];
    const allHorizontal = level.lamps.every((l) => l.railType === "horizontal");

    if (allHorizontal) {
      const count = level.lamps.length;
      const bottomY = 630;
      const laneSpacing = count === 2 ? 52 : 42;
      const baseY = bottomY - (count - 1) * laneSpacing;
      const y = baseY + lampIdx * laneSpacing;
      const tDepth = (y - 510) / 130;
      const persp = 0.94 + tDepth * 0.14;
      const normX = (stop.cx - GRID_W / 2) / (GRID_W / 2); // -1..1
      const x = STAGE_W / 2 + normX * 335 * persp;
      return { x, y, scale: 0.9 + tDepth * 0.16 };
    }

    // Mixed depth / combination gantry / horizontal cues: 3 dedicated stage bays
    const bayCount = level.lamps.length;
    const bayCenters = bayCount === 2 ? [395, 805] : [282, 600, 918];
    const bayCx = bayCenters[lampIdx] ?? STAGE_W / 2;

    // 3 evenly spaced depth tiers pushed comfortably toward bottom of the stage
    const depthY = [530, 581, 632];
    const depthScale = [0.85, 0.98, 1.12];
    const y = depthY[stop.depth] ?? 581;
    const scale = depthScale[stop.depth] ?? 0.98;

    const uniqueCx = [...new Set(lamp.stops.map((s) => s.cx))].sort((a, b) => a - b);
    let x = bayCx;
    if (uniqueCx.length > 1) {
      const idx = uniqueCx.indexOf(stop.cx);
      const frac = idx / (uniqueCx.length - 1) - 0.5;
      const span = Math.min(185, (uniqueCx.length - 1) * 72);
      x = bayCx + frac * span * (0.93 + stop.depth * 0.06);
    }
    return { x, y, scale };
  }

  clientToStage(clientX, clientY) {
    const rect = this.canvas.getBoundingClientRect();
    return {
      x: ((clientX - rect.left) / rect.width) * STAGE_W,
      y: ((clientY - rect.top) / rect.height) * STAGE_H,
    };
  }

  hitTest(level, lampStates, sx, sy, isTouch = false) {
    if (this.curtainClosed > 0.25) return null;
    const lampPad = isTouch ? 42 : 32;
    const stopPad = isTouch ? 28 : 18;
    for (let i = level.lamps.length - 1; i >= 0; i--) {
      const vp = this.lampVisualPos[i] || this.getStopStagePos(level, i, lampStates[i].stopIndex);
      const dx = sx - vp.x;
      const dy = sy - (vp.y - 10 * vp.scale);
      if (Math.hypot(dx, dy) <= lampPad * vp.scale) {
        return { type: "lamp", lampIndex: i };
      }
    }
    for (let i = 0; i < level.lamps.length; i++) {
      const stops = level.lamps[i].stops;
      for (let s = 0; s < stops.length; s++) {
        const p = this.getStopStagePos(level, i, s);
        if (Math.hypot(sx - p.x, sy - p.y) <= stopPad) {
          return { type: "stop", lampIndex: i, stopIndex: s };
        }
      }
    }
    return null;
  }

  nearestStopForLamp(level, lampIdx, sx, sy) {
    const stops = level.lamps[lampIdx].stops;
    let bestIdx = 0;
    let bestDist = Infinity;
    for (let s = 0; s < stops.length; s++) {
      const p = this.getStopStagePos(level, lampIdx, s);
      const d = Math.hypot(sx - p.x, sy - p.y);
      if (d < bestDist) {
        bestDist = d;
        bestIdx = s;
      }
    }
    return bestIdx;
  }

  render(dt, state) {
    const {
      level,
      lampStates,
      evaluation,
      selectedLamp,
      workLights,
      solved,
      time,
    } = state;

    // Update curtain animation even before level loads
    if (this.curtainAnim) {
      const anim = this.curtainAnim;
      if (anim.delay > 0) {
        anim.delay = Math.max(0, anim.delay - dt);
      } else {
        anim.elapsed += dt;
        const t = Math.min(1, anim.elapsed / anim.duration);
        this.curtainClosed = lerp(anim.from, anim.to, easeInOutCubic(t));
        if (t >= 1) {
          const done = anim.onDone;
          this.curtainAnim = null;
          if (done) done();
        }
      }
    }

    const ctx = this.ctx;
    ctx.save();
    ctx.scale(this.dpr, this.dpr);

    ctx.fillStyle = "#08060c";
    ctx.fillRect(0, 0, STAGE_W, STAGE_H);

    if (level && evaluation) {
      const wlTarget = workLights ? 1 : 0;
      this.workLightBlend += (wlTarget - this.workLightBlend) * Math.min(1, dt * 14);
      const cgTarget = solved ? 1 : 0;
      this.curtainGlow += (cgTarget - this.curtainGlow) * Math.min(1, dt * 3.0);

      for (let i = 0; i < level.lamps.length; i++) {
        const target = this.getStopStagePos(level, i, lampStates[i].stopIndex);
        if (!this.lampVisualPos[i]) {
          this.lampVisualPos[i] = { ...target };
        } else {
          const k = Math.min(1, dt * 16);
          this.lampVisualPos[i].x = lerp(this.lampVisualPos[i].x, target.x, k);
          this.lampVisualPos[i].y = lerp(this.lampVisualPos[i].y, target.y, k);
          this.lampVisualPos[i].scale = lerp(this.lampVisualPos[i].scale, target.scale, k);
        }
      }

      for (const d of this.dust) {
        d.x += (d.vx + Math.sin(time * 0.7 + d.phase) * 4) * dt;
        d.y += d.vy * dt;
        if (d.y < 36) {
          d.y = 620;
          d.x = 130 + Math.random() * 940;
        }
        if (d.x < 100) d.x = 1100;
        if (d.x > 1100) d.x = 100;
      }

      for (let i = this.celebrationParticles.length - 1; i >= 0; i--) {
        const p = this.celebrationParticles[i];
        p.x += p.vx * dt;
        p.y += p.vy * dt;
        p.vy += 42 * dt;
        p.life -= p.decay * dt;
        if (p.life <= 0) this.celebrationParticles.splice(i, 1);
      }

      // 1. Painted scenic backdrop filling the proscenium stage
      this._drawBackdrop(ctx, level);

      // 2. Cyclorama target underpainting & live projected additive RGB light
      //    (on solve, unlit squares, dark box, and grid smoothly disappear!)
      this._drawCyclorama(ctx, level, lampStates, evaluation, selectedLamp, solved);

      // 3. 2.5D warm parquet theater stage floor
      ctx.drawImage(this.parquetCanvas, 0, FLOOR_TOP);

      // 4. Play-themed side stage props / flats on left & right wings
      this._drawStageProps(ctx, level.propsTheme);

      // 5. Pre-set brass rails (including mechanical Combination Gantry Rails!)
      this._drawRails(ctx, level, lampStates, evaluation, selectedLamp);

      // 6. Volumetric light cones
      const beamIntensity = 1 - this.workLightBlend;
      if (beamIntensity > 0.02) {
        this._drawVolumetricBeams(ctx, evaluation, beamIntensity, time);
      }

      // 7. Floating atmospheric dust motes
      this._drawDust(ctx, beamIntensity, time);

      // 8. Physical vintage spotlights on rails (sorted back-to-front by Y)
      const lampOrder = level.lamps
        .map((_, i) => i)
        .sort((a, b) => (this.lampVisualPos[a]?.y || 0) - (this.lampVisualPos[b]?.y || 0));
      for (const i of lampOrder) {
        this._drawSpotlight(
          ctx,
          level,
          i,
          lampStates[i],
          evaluation.lampProjections[i],
          i === selectedLamp,
          beamIntensity
        );
      }

      // 9. Work Lights banner
      if (this.workLightBlend > 0.15) {
        ctx.save();
        ctx.globalAlpha = this.workLightBlend * 0.92;
        ctx.fillStyle = "rgba(254, 243, 199, 0.10)";
        ctx.fillRect(CYC.x, CYC.y, CYC.w, CYC.h);
        ctx.fillStyle = "rgba(18, 14, 24, 0.84)";
        ctx.strokeStyle = "rgba(251, 191, 36, 0.72)";
        ctx.lineWidth = 1.2;
        this._roundRect(ctx, STAGE_W / 2 - 122, 42, 244, 26, 13);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = "#fde68a";
        ctx.font = "600 12px 'Inter', system-ui, sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText("WORK LIGHTS ON — TARGET VIEW", STAGE_W / 2, 55);
        ctx.restore();
      }

      // 10. Celebration golden sparkles
      if (this.celebrationParticles.length > 0) {
        ctx.save();
        ctx.globalCompositeOperation = "lighter";
        for (const p of this.celebrationParticles) {
          ctx.fillStyle = `hsla(${p.hue}, 95%, 68%, ${Math.max(0, p.life)})`;
          ctx.beginPath();
          ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.restore();
      }
    }

    // 11. Realistic pleated velvet proscenium curtains, golden ropes, tassels & valance
    this._drawProsceniumCurtains(ctx, time);

    ctx.restore();
  }

  _drawBackdrop(ctx, level) {
    const img = this.backdropCache.get(level.backdrop);
    const bx = 64;
    const by = 14;
    const bw = STAGE_W - 128;
    const bh = FLOOR_TOP - by + 6;

    ctx.save();
    ctx.beginPath();
    ctx.rect(bx, by, bw, bh);
    ctx.clip();

    if (img && img.complete && img.naturalWidth > 0) {
      const scale = Math.max(bw / img.naturalWidth, bh / img.naturalHeight);
      const dw = img.naturalWidth * scale;
      const dh = img.naturalHeight * scale;
      const dx = bx + (bw - dw) / 2;
      const dy = by + (bh - dh) / 2;
      ctx.drawImage(img, dx, dy, dw, dh);
    } else {
      const grad = ctx.createLinearGradient(0, by, 0, by + bh);
      grad.addColorStop(0, "#100c18");
      grad.addColorStop(1, "#07050c");
      ctx.fillStyle = grad;
      ctx.fillRect(bx, by, bw, bh);
    }

    // Lighter atmospheric tint so the painted backdrop shines clearly even during puzzling
    const dimAlpha = Math.max(0.04, 0.22 - this.curtainGlow * 0.18 - this.workLightBlend * 0.10);
    ctx.fillStyle = `rgba(6, 4, 12, ${dimAlpha})`;
    ctx.fillRect(bx, by, bw, bh);

    if (this.curtainGlow > 0.01) {
      const g = ctx.createRadialGradient(STAGE_W / 2, 220, 40, STAGE_W / 2, 220, 480);
      g.addColorStop(0, `rgba(255, 224, 150, ${0.20 * this.curtainGlow})`);
      g.addColorStop(1, "rgba(255, 224, 150, 0)");
      ctx.fillStyle = g;
      ctx.fillRect(bx, by, bw, bh);
    }
    ctx.restore();
  }

  _drawCyclorama(ctx, level, lampStates, evaluation, selectedLamp, solved) {
    ctx.save();

    // Playfield visibility fades smoothly to 0 on Curtain Up! leaving ONLY backdrop + lights!
    const fieldVis = 1 - this.curtainGlow;

    // 1. Translucent cyclorama backing (more transparent so background painting shines through!)
    if (fieldVis > 0.01) {
      const bgAlpha = lerp(0.46, 0.56, this.workLightBlend) * fieldVis;
      ctx.fillStyle = `rgba(8, 7, 14, ${bgAlpha})`;
      ctx.fillRect(CYC.x, CYC.y, CYC.w, CYC.h);

      // 2. Dark underpainted target patches (also fade cleanly once solved so pure light shines!)
      const target = level.target;
      for (let y = 0; y < GRID_H; y++) {
        for (let x = 0; x < GRID_W; x++) {
          const c = target[y][x];
          if (!c) continue;
          const dim = TARGET_DIM_RGB[c];
          const wl = TARGET_WORKLIGHT_RGB[c];
          const r = Math.round(lerp(dim[0], wl[0], this.workLightBlend));
          const g = Math.round(lerp(dim[1], wl[1], this.workLightBlend));
          const b = Math.round(lerp(dim[2], wl[2], this.workLightBlend));

          const px = CYC.x + x * CYC.subW;
          const py = CYC.y + y * CYC.subH;
          ctx.fillStyle = `rgba(${r}, ${g}, ${b}, ${0.84 * fieldVis})`;
          ctx.fillRect(px + 0.5, py + 0.5, CYC.subW - 1, CYC.subH - 1);

          if (this.workLightBlend > 0.05) {
            ctx.strokeStyle = `rgba(${Math.min(255, r + 55)}, ${Math.min(255, g + 55)}, ${Math.min(255, b + 55)}, ${0.42 * this.workLightBlend * fieldVis})`;
            ctx.lineWidth = 1;
            ctx.strokeRect(px + 1, py + 1, CYC.subW - 2, CYC.subH - 2);
          }
        }
      }
    }

    // 3. Live projected additive RGB light (stays brilliantly illuminated during Curtain Up!)
    const lightAlpha = 1 - this.workLightBlend;
    if (lightAlpha > 0.01) {
      const lctx = this.lightCtx;
      lctx.clearRect(0, 0, CYC.w, CYC.h);
      lctx.globalCompositeOperation = "lighter";

      for (const proj of evaluation.lampProjections) {
        if (!proj.active) continue;
        const [lr, lg, lb] = LIGHT_RGB_VEC[proj.color];
        const cellW = proj.scale * CYC.subW;
        const cellH = proj.scale * CYC.subH;

        lctx.fillStyle = `rgba(${lr}, ${lg}, ${lb}, ${lerp(0.18, 0.26, this.curtainGlow)})`;
        for (let r = 0; r < proj.size; r++) {
          for (let c = 0; c < proj.size; c++) {
            if (!proj.mask[r][c]) continue;
            const px = (proj.x0 + c * proj.scale) * CYC.subW;
            const py = (proj.y0 + r * proj.scale) * CYC.subH;
            lctx.fillRect(px - 3, py - 3, cellW + 6, cellH + 6);
          }
        }

        lctx.fillStyle = `rgba(${lr}, ${lg}, ${lb}, 0.88)`;
        for (let r = 0; r < proj.size; r++) {
          for (let c = 0; c < proj.size; c++) {
            if (!proj.mask[r][c]) continue;
            const px = (proj.x0 + c * proj.scale) * CYC.subW;
            const py = (proj.y0 + r * proj.scale) * CYC.subH;
            lctx.fillRect(px + 0.5, py + 0.5, cellW - 1, cellH - 1);
          }
        }
      }

      lctx.globalCompositeOperation = "source-over";

      ctx.save();
      ctx.globalAlpha = lightAlpha;
      ctx.globalCompositeOperation = "screen";
      ctx.drawImage(this.lightCanvas, CYC.x, CYC.y);
      if (this.curtainGlow > 0.02) {
        ctx.globalAlpha = lightAlpha * this.curtainGlow * 0.48;
        ctx.filter = "blur(9px)";
        ctx.drawImage(this.lightCanvas, CYC.x, CYC.y);
        ctx.filter = "none";
      }
      ctx.restore();
    }

    // 4. Grid lines, half-step ticks, aim frame, and brass borders (all fade out on Curtain Up!)
    if (fieldVis > 0.01) {
      const gridAlpha = (0.14 + this.workLightBlend * 0.14) * fieldVis;
      ctx.strokeStyle = `rgba(232, 218, 190, ${gridAlpha})`;
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (let c = 0; c <= MAJOR_W; c++) {
        const gx = CYC.x + c * CYC.majW;
        ctx.moveTo(gx, CYC.y);
        ctx.lineTo(gx, CYC.y + CYC.h);
      }
      for (let r = 0; r <= MAJOR_H; r++) {
        const gy = CYC.y + r * CYC.majH;
        ctx.moveTo(CYC.x, gy);
        ctx.lineTo(CYC.x + CYC.w, gy);
      }
      ctx.stroke();

      const hasHalfDepth = level.lamps.some((l) => l.stops.some((s) => s.depth === 0));
      if (hasHalfDepth) {
        ctx.strokeStyle = `rgba(226, 212, 184, ${(0.045 + this.workLightBlend * 0.08) * fieldVis})`;
        ctx.setLineDash([2, 4]);
        ctx.beginPath();
        for (let c = 1; c < GRID_W; c += 2) {
          const gx = CYC.x + c * CYC.subW;
          ctx.moveTo(gx, CYC.y);
          ctx.lineTo(gx, CYC.y + CYC.h);
        }
        for (let r = 1; r < GRID_H; r += 2) {
          const gy = CYC.y + r * CYC.subH;
          ctx.moveTo(CYC.x, gy);
          ctx.lineTo(CYC.x + CYC.w, gy);
        }
        ctx.stroke();
        ctx.setLineDash([]);
      }

      // Matched target cell clues: crisp high-contrast gold outline on every target cell
      // illuminated with its exact required color (fades out during Work Lights & Curtain Up!)
      const matchAlpha = fieldVis * (1 - this.workLightBlend);
      if (matchAlpha > 0.04) {
        const target = level.target;
        const projGrid = evaluation.grid;
        const drawMatchedBox = (px, py, bw, bh) => {
          ctx.save();
          ctx.globalAlpha = matchAlpha;
          // Dark contrast halo so the gold outline pops even on bright Yellow & White tiles
          ctx.strokeStyle = "rgba(10, 7, 16, 0.78)";
          ctx.lineWidth = 3.4;
          ctx.strokeRect(px + 2, py + 2, bw - 4, bh - 4);
          // Warm gleaming theater gold outline
          ctx.strokeStyle = "#fde047";
          ctx.lineWidth = 1.6;
          ctx.strokeRect(px + 2, py + 2, bw - 4, bh - 4);
          ctx.restore();
        };

        for (let mr = 0; mr < MAJOR_H; mr++) {
          for (let mc = 0; mc < MAJOR_W; mc++) {
            const sx = mc * 2;
            const sy = mr * 2;
            const t00 = target[sy][sx];
            const t10 = target[sy][sx + 1];
            const t01 = target[sy + 1][sx];
            const t11 = target[sy + 1][sx + 1];

            // Uniform 1x major target tile -> draw one clean major-cell gold outline
            if (t00 !== 0 && t00 === t10 && t00 === t01 && t00 === t11) {
              if (
                projGrid[sy][sx] === t00 &&
                projGrid[sy][sx + 1] === t00 &&
                projGrid[sy + 1][sx] === t00 &&
                projGrid[sy + 1][sx + 1] === t00
              ) {
                drawMatchedBox(CYC.x + mc * CYC.majW, CYC.y + mr * CYC.majH, CYC.majW, CYC.majH);
              }
            } else {
              // Subdivided 0.5x target tile -> outline each matched half-cell cleanly
              for (let dy = 0; dy < 2; dy++) {
                for (let dx = 0; dx < 2; dx++) {
                  const tc = target[sy + dy][sx + dx];
                  if (tc !== 0 && projGrid[sy + dy][sx + dx] === tc) {
                    drawMatchedBox(
                      CYC.x + (sx + dx) * CYC.subW,
                      CYC.y + (sy + dy) * CYC.subH,
                      CYC.subW,
                      CYC.subH
                    );
                  }
                }
              }
            }
          }
        }
      }

      if (this.workLightBlend < 0.3 && selectedLamp >= 0 && selectedLamp < evaluation.lampProjections.length) {
        const proj = evaluation.lampProjections[selectedLamp];
        const fx = CYC.x + proj.x0 * CYC.subW;
        const fy = CYC.y + proj.y0 * CYC.subH;
        const fw = proj.projW * CYC.subW;
        const fh = proj.projH * CYC.subH;
        const col = LIGHT_HEX[proj.color] || "#e2c48d";

        ctx.save();
        ctx.strokeStyle = col;
        ctx.globalAlpha = (proj.active ? 0.56 : 0.26) * fieldVis;
        ctx.lineWidth = 1.6;
        ctx.setLineDash([6, 5]);
        ctx.strokeRect(fx + 1, fy + 1, fw - 2, fh - 2);
        ctx.setLineDash([]);
        ctx.restore();
      }

      // Brass cyclorama border & corner brackets
      ctx.strokeStyle = `rgba(212, 163, 83, ${0.38 * fieldVis})`;
      ctx.lineWidth = 1.8;
      ctx.strokeRect(CYC.x - 1, CYC.y - 1, CYC.w + 2, CYC.h + 2);

      const bLen = 13;
      ctx.strokeStyle = `rgba(230, 189, 106, ${0.85 * fieldVis})`;
      ctx.lineWidth = 2.4;
      const corners = [
        [CYC.x - 3, CYC.y - 3, 1, 1],
        [CYC.x + CYC.w + 3, CYC.y - 3, -1, 1],
        [CYC.x - 3, CYC.y + CYC.h + 3, 1, -1],
        [CYC.x + CYC.w + 3, CYC.y + CYC.h + 3, -1, -1],
      ];
      for (const [cx, cy, dx, dy] of corners) {
        ctx.beginPath();
        ctx.moveTo(cx, cy + dy * bLen);
        ctx.lineTo(cx, cy);
        ctx.lineTo(cx + dx * bLen, cy);
        ctx.stroke();
      }
    }

    ctx.restore();
  }

  /** Draw theatrical wooden flats & silhouetted stage props standing along the left & right wings. */
  _drawStageProps(ctx, theme) {
    ctx.save();
    const baseY = FLOOR_TOP + 54;

    const drawPedestalShadow = (x, y, rx, ry) => {
      ctx.fillStyle = "rgba(0, 0, 0, 0.52)";
      ctx.beginPath();
      ctx.ellipse(x, y, rx, ry, 0, 0, Math.PI * 2);
      ctx.fill();
    };

    if (theme === "verona") {
      // Left: Verona stone balustrade flat + wrought-iron lantern post
      drawPedestalShadow(138, baseY + 6, 48, 12);
      ctx.fillStyle = "#1b141a";
      ctx.strokeStyle = "rgba(212, 175, 118, 0.28)";
      ctx.lineWidth = 1.4;
      this._roundRect(ctx, 94, baseY - 76, 86, 80, 4);
      ctx.fill();
      ctx.stroke();
      // Baluster cutouts
      ctx.fillStyle = "#0e0a10";
      for (let i = 0; i < 4; i++) {
        this._roundRect(ctx, 104 + i * 18, baseY - 62, 10, 48, 4);
        ctx.fill();
      }
      // Tall antique street lamp
      ctx.strokeStyle = "#2b232a";
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.moveTo(186, baseY + 12);
      ctx.lineTo(186, baseY - 122);
      ctx.stroke();
      ctx.fillStyle = "rgba(255, 210, 125, 0.32)";
      ctx.beginPath();
      ctx.arc(186, baseY - 126, 12, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#ffe5a3";
      ctx.beginPath();
      ctx.arc(186, baseY - 126, 4.5, 0, Math.PI * 2);
      ctx.fill();

      // Right: Potted Italian cypress trees (stage props)
      drawPedestalShadow(1058, baseY + 10, 44, 11);
      ctx.fillStyle = "#241715";
      ctx.fillRect(1042, baseY - 24, 32, 30);
      ctx.fillStyle = "#131c15";
      ctx.beginPath();
      ctx.moveTo(1058, baseY - 165);
      ctx.quadraticCurveTo(1082, baseY - 95, 1072, baseY - 22);
      ctx.lineTo(1044, baseY - 22);
      ctx.quadraticCurveTo(1034, baseY - 95, 1058, baseY - 165);
      ctx.fill();
    } else if (theme === "forest") {
      // Left & Right: Theatrical gnarled tree stump props + glowing fairy mushroom silhouettes
      drawPedestalShadow(132, baseY + 14, 52, 13);
      ctx.fillStyle = "#171412";
      ctx.beginPath();
      ctx.moveTo(92, baseY + 14);
      ctx.lineTo(102, baseY - 115);
      ctx.lineTo(138, baseY - 135);
      ctx.lineTo(156, baseY - 82);
      ctx.lineTo(176, baseY + 14);
      ctx.closePath();
      ctx.fill();
      // Fern cluster right
      drawPedestalShadow(1062, baseY + 14, 52, 13);
      ctx.fillStyle = "#121f18";
      for (const ang of [-0.6, -0.2, 0.25, 0.65]) {
        ctx.save();
        ctx.translate(1060, baseY + 8);
        ctx.rotate(ang);
        ctx.beginPath();
        ctx.ellipse(0, -42, 11, 44, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }
      // Subtle glowing firefly mushrooms on apron wings
      for (const [mx, my] of [[156, baseY + 12], [170, baseY + 18], [1034, baseY + 15]]) {
        ctx.fillStyle = "rgba(80, 240, 190, 0.45)";
        ctx.beginPath();
        ctx.arc(mx, my - 8, 7, Math.PI, 0);
        ctx.fill();
        ctx.fillStyle = "#2b3230";
        ctx.fillRect(mx - 2, my - 8, 4, 9);
      }
    } else if (theme === "elsinore") {
      // Left & Right: Gothic castle parapet flats + iron braziers
      for (const [bx, dir] of [[92, 1], [1024, -1]]) {
        drawPedestalShadow(bx + 42, baseY + 10, 50, 12);
        ctx.fillStyle = "#181822";
        ctx.strokeStyle = "rgba(170, 185, 210, 0.22)";
        ctx.lineWidth = 1.2;
        ctx.fillRect(bx, baseY - 88, 84, 96);
        ctx.strokeRect(bx, baseY - 88, 84, 96);
        // Crenellations
        for (let k = 0; k < 3; k++) {
          ctx.fillRect(bx + k * 30, baseY - 108, 22, 22);
        }
        // Iron tripod brazier
        const fx = dir > 0 ? bx + 98 : bx - 16;
        ctx.strokeStyle = "#2b2833";
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(fx - 10, baseY + 14);
        ctx.lineTo(fx, baseY - 40);
        ctx.lineTo(fx + 10, baseY + 14);
        ctx.stroke();
        ctx.fillStyle = "#231e2b";
        ctx.beginPath();
        ctx.arc(fx, baseY - 42, 13, 0, Math.PI);
        ctx.fill();
      }
    } else if (theme === "tempest") {
      // Left: Jagged coastal rock prop + wooden crate
      drawPedestalShadow(132, baseY + 12, 52, 13);
      ctx.fillStyle = "#141821";
      ctx.beginPath();
      ctx.moveTo(86, baseY + 14);
      ctx.lineTo(106, baseY - 96);
      ctx.lineTo(138, baseY - 68);
      ctx.lineTo(164, baseY - 112);
      ctx.lineTo(186, baseY + 14);
      ctx.closePath();
      ctx.fill();
      // Right: Ship timber bollard, coiled rope & angled mast spar
      drawPedestalShadow(1064, baseY + 14, 48, 12);
      ctx.strokeStyle = "#2b1d16";
      ctx.lineWidth = 8;
      ctx.beginPath();
      ctx.moveTo(1096, baseY + 14);
      ctx.lineTo(1042, baseY - 148);
      ctx.stroke();
      ctx.fillStyle = "#2b1d15";
      this._roundRect(ctx, 1044, baseY - 34, 24, 44, 5);
      ctx.fill();
      ctx.strokeStyle = "#8a6d46";
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.ellipse(1056, baseY - 12, 16, 6, 0, 0, Math.PI * 2);
      ctx.stroke();
    } else if (theme === "macbeth") {
      // Left: Standing Highland stone monolith flat
      drawPedestalShadow(132, baseY + 12, 42, 11);
      ctx.fillStyle = "#181720";
      ctx.beginPath();
      ctx.moveTo(108, baseY + 14);
      ctx.lineTo(116, baseY - 122);
      ctx.lineTo(148, baseY - 134);
      ctx.lineTo(160, baseY + 14);
      ctx.closePath();
      ctx.fill();
      // Right: Silhouetted iron cauldron prop with faint eerie emerald ember glow
      drawPedestalShadow(1056, baseY + 14, 38, 11);
      ctx.fillStyle = "rgba(48, 220, 120, 0.22)";
      ctx.beginPath();
      ctx.ellipse(1056, baseY - 36, 24, 9, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#14121a";
      ctx.beginPath();
      ctx.arc(1056, baseY - 14, 28, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = "#3a3544";
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.ellipse(1056, baseY - 34, 24, 6, 0, 0, Math.PI * 2);
      ctx.stroke();
    } else if (theme === "oz") {
      // Left & Right: Art-Deco Emerald crystal spire flats
      for (const sx of [136, 1064]) {
        drawPedestalShadow(sx, baseY + 12, 40, 10);
        ctx.fillStyle = "#102b1e";
        ctx.strokeStyle = "rgba(52, 232, 120, 0.35)";
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.moveTo(sx - 26, baseY + 10);
        ctx.lineTo(sx - 18, baseY - 90);
        ctx.lineTo(sx, baseY - 148);
        ctx.lineTo(sx + 18, baseY - 90);
        ctx.lineTo(sx + 26, baseY + 10);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = "rgba(40, 224, 110, 0.22)";
        ctx.beginPath();
        ctx.moveTo(sx, baseY - 140);
        ctx.lineTo(sx + 12, baseY - 88);
        ctx.lineTo(sx, baseY - 26);
        ctx.lineTo(sx - 12, baseY - 88);
        ctx.closePath();
        ctx.fill();
      }
    } else if (theme === "cyrano") {
      // Left: Parisian antique gas lamp; Right: Wrought-iron balcony flat
      drawPedestalShadow(146, baseY + 14, 34, 9);
      ctx.strokeStyle = "#2c242e";
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.moveTo(146, baseY + 12);
      ctx.lineTo(146, baseY - 130);
      ctx.stroke();
      ctx.fillStyle = "rgba(255, 206, 130, 0.34)";
      ctx.beginPath();
      ctx.arc(146, baseY - 134, 13, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#ffebb0";
      ctx.beginPath();
      ctx.arc(146, baseY - 134, 4.5, 0, Math.PI * 2);
      ctx.fill();
      drawPedestalShadow(1056, baseY + 12, 46, 11);
      ctx.fillStyle = "#19131d";
      ctx.strokeStyle = "rgba(218, 175, 110, 0.30)";
      ctx.lineWidth = 1.5;
      this._roundRect(ctx, 1014, baseY - 82, 82, 88, 4);
      ctx.fill();
      ctx.stroke();
    } else if (theme === "nutcracker") {
      // Left & Right: Frosted candy-striped proscenium pillars + golden star topper
      for (const px of [140, 1060]) {
        drawPedestalShadow(px, baseY + 14, 30, 9);
        ctx.fillStyle = "#2c121b";
        this._roundRect(ctx, px - 14, baseY - 128, 28, 138, 6);
        ctx.fill();
        ctx.strokeStyle = "rgba(248, 224, 180, 0.42)";
        ctx.lineWidth = 4;
        for (let sy = baseY - 114; sy < baseY + 2; sy += 24) {
          ctx.beginPath();
          ctx.moveTo(px - 12, sy);
          ctx.lineTo(px + 12, sy - 10);
          ctx.stroke();
        }
        ctx.fillStyle = "#fde073";
        ctx.beginPath();
        ctx.arc(px, baseY - 136, 7, 0, Math.PI * 2);
        ctx.fill();
      }
    } else if (theme === "faust") {
      // Left: Tall Gothic bookcase flat; Right: Alchemist tripod & glowing violet alembic flask
      drawPedestalShadow(138, baseY + 12, 44, 11);
      ctx.fillStyle = "#18131a";
      ctx.strokeStyle = "rgba(180, 145, 95, 0.28)";
      ctx.lineWidth = 1.4;
      this._roundRect(ctx, 98, baseY - 136, 78, 144, 5);
      ctx.fill();
      ctx.stroke();
      for (const sy of [-104, -72, -40]) {
        ctx.beginPath();
        ctx.moveTo(104, baseY + sy);
        ctx.lineTo(170, baseY + sy);
        ctx.stroke();
      }
      drawPedestalShadow(1058, baseY + 14, 32, 9);
      ctx.strokeStyle = "#362b3b";
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(1040, baseY + 12);
      ctx.lineTo(1058, baseY - 52);
      ctx.lineTo(1076, baseY + 12);
      ctx.stroke();
      ctx.fillStyle = "rgba(192, 92, 255, 0.36)";
      ctx.beginPath();
      ctx.arc(1058, baseY - 62, 16, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = "#c084fc";
      ctx.lineWidth = 1.6;
      ctx.stroke();
    } else if (theme === "swanlake") {
      // Left & Right: Lakeside cattail reeds
      for (const [rx, dir] of [[140, 1], [1060, -1]]) {
        drawPedestalShadow(rx, baseY + 14, 44, 10);
        ctx.strokeStyle = "#1b2b34";
        ctx.lineWidth = 3;
        for (const ox of [-18, -6, 6, 18]) {
          ctx.beginPath();
          ctx.moveTo(rx + ox, baseY + 12);
          ctx.quadraticCurveTo(rx + ox + dir * 8, baseY - 52, rx + ox + dir * 16, baseY - 102 + Math.abs(ox));
          ctx.stroke();
          ctx.fillStyle = "#2b1f22";
          ctx.beginPath();
          ctx.ellipse(rx + ox + dir * 14, baseY - 88 + Math.abs(ox), 3.5, 11, dir * 0.15, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    } else if (theme === "venice") {
      // Left & Right: Striped Venetian mooring poles (pali da casada) + canal lanterns
      for (const px of [140, 1060]) {
        drawPedestalShadow(px, baseY + 14, 24, 8);
        ctx.fillStyle = "#26121b";
        this._roundRect(ctx, px - 9, baseY - 122, 18, 134, 4);
        ctx.fill();
        ctx.strokeStyle = "rgba(218, 172, 92, 0.55)";
        ctx.lineWidth = 3.2;
        for (let sy = baseY - 104; sy < baseY + 4; sy += 22) {
          ctx.beginPath();
          ctx.moveTo(px - 8, sy);
          ctx.lineTo(px + 8, sy - 8);
          ctx.stroke();
        }
        ctx.fillStyle = "#c89d52";
        ctx.beginPath();
        ctx.arc(px, baseY - 126, 10, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = "rgba(255, 206, 115, 0.30)";
        ctx.beginPath();
        ctx.arc(px, baseY - 126, 17, 0, Math.PI * 2);
        ctx.fill();
      }
    } else {
      // Opera (Phantom): Ornate golden standing candelabras & velvet rope stanchions
      for (const cx of [140, 1060]) {
        drawPedestalShadow(cx, baseY + 14, 26, 8);
        ctx.strokeStyle = "#b88a42";
        ctx.lineWidth = 3.2;
        ctx.beginPath();
        ctx.moveTo(cx, baseY + 10);
        ctx.lineTo(cx, baseY - 96);
        ctx.moveTo(cx - 18, baseY - 78);
        ctx.quadraticCurveTo(cx, baseY - 62, cx + 18, baseY - 78);
        ctx.stroke();
        ctx.fillStyle = "#7a5926";
        ctx.beginPath();
        ctx.ellipse(cx, baseY + 10, 16, 5, 0, 0, Math.PI * 2);
        ctx.fill();
        for (const [fx, fy] of [[cx, baseY - 102], [cx - 18, baseY - 84], [cx + 18, baseY - 84]]) {
          ctx.fillStyle = "rgba(255, 212, 112, 0.35)";
          ctx.beginPath();
          ctx.arc(fx, fy, 9, 0, Math.PI * 2);
          ctx.fill();
          ctx.fillStyle = "#fff1bd";
          ctx.beginPath();
          ctx.ellipse(fx, fy, 2.6, 5, 0, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }

    ctx.restore();
  }

  /**
   * Draw pre-set brass lighting rails (battens), including mechanical Combination Gantry Rails
   * (horizontal sliding bridge moving smoothly along vertical Upstage/Downstage tracks!).
   */
  _drawRails(ctx, level, lampStates, evaluation, selectedLamp) {
    ctx.save();
    for (let i = 0; i < level.lamps.length; i++) {
      const lamp = level.lamps[i];
      const stops = lamp.stops;
      const pts = stops.map((_, s) => this.getStopStagePos(level, i, s));
      const isSelected = i === selectedLamp;
      const projCol = evaluation?.lampProjections?.[i]?.color;
      const accent = LIGHT_HEX[projCol || lamp.baseColor] || "#d4a353";

      const drawBrassTrack = (x1, y1, x2, y2, width = 5.5, highlight = isSelected) => {
        ctx.lineCap = "round";
        ctx.strokeStyle = "rgba(0, 0, 0, 0.72)";
        ctx.lineWidth = width + 3.5;
        ctx.beginPath();
        ctx.moveTo(x1, y1 + 2);
        ctx.lineTo(x2, y2 + 2);
        ctx.stroke();

        ctx.strokeStyle = highlight ? "#d4a75c" : "#70593c";
        ctx.lineWidth = width;
        ctx.beginPath();
        ctx.moveTo(x1, y1);
        ctx.lineTo(x2, y2);
        ctx.stroke();

        if (highlight) {
          ctx.strokeStyle = accent;
          ctx.globalAlpha = 0.3;
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.moveTo(x1, y1 - 1);
          ctx.lineTo(x2, y2 - 1);
          ctx.stroke();
          ctx.globalAlpha = 1;
        }
      };

      const uniqueDepths = [...new Set(stops.map((s) => s.depth))].sort((a, b) => a - b);
      const uniqueCx = [...new Set(stops.map((s) => s.cx))].sort((a, b) => a - b);
      const isComboGantry = uniqueDepths.length > 1 && uniqueCx.length > 1;

      if (isComboGantry) {
        // Mechanical Combination Rail: Two vertical depth guide rails + a moving horizontal bridge rail!
        const minX = Math.min(...pts.map((p) => p.x)) - 14;
        const maxX = Math.max(...pts.map((p) => p.x)) + 14;
        const minY = Math.min(...pts.map((p) => p.y));
        const maxY = Math.max(...pts.map((p) => p.y));

        // Left & Right fixed vertical guide rails
        drawBrassTrack(minX, minY - 6, minX, maxY + 6, 4.5, false);
        drawBrassTrack(maxX, minY - 6, maxX, maxY + 6, 4.5, false);

        // Faint dashed guide lines for alternate depth rows
        ctx.save();
        ctx.strokeStyle = "rgba(212, 167, 92, 0.22)";
        ctx.setLineDash([4, 5]);
        ctx.lineWidth = 1.5;
        for (const d of uniqueDepths) {
          const rowPts = pts.filter((_, s) => stops[s].depth === d);
          if (rowPts.length > 0) {
            const ry = rowPts[0].y;
            ctx.beginPath();
            ctx.moveTo(minX, ry);
            ctx.lineTo(maxX, ry);
            ctx.stroke();
          }
        }
        ctx.setLineDash([]);
        ctx.restore();

        // Moving horizontal crossbar bridge synced with the spotlight's live animated Y!
        const bridgeY = this.lampVisualPos[i]?.y ?? pts[lampStates[i].stopIndex].y;
        drawBrassTrack(minX, bridgeY, maxX, bridgeY, 6, isSelected);

        // Brass sliding trolley carriages gripping left & right vertical rails
        for (const gx of [minX, maxX]) {
          ctx.fillStyle = "#3b2d20";
          ctx.strokeStyle = isSelected ? "#f5cf7f" : "#9c7b4a";
          ctx.lineWidth = 1.4;
          this._roundRect(ctx, gx - 5, bridgeY - 7, 10, 14, 3);
          ctx.fill();
          ctx.stroke();
        }
      } else {
        // Single-axis horizontal or pure vertical depth rail
        for (let a = 0; a < stops.length; a++) {
          for (let b = a + 1; b < stops.length; b++) {
            const sa = stops[a];
            const sb = stops[b];
            const sameDepth = sa.depth === sb.depth;
            const sameCx = sa.cx === sb.cx;
            if (!sameDepth && !sameCx) continue;

            const hasBetween = stops.some((sm, m) => {
              if (m === a || m === b) return false;
              if (sameDepth && sm.depth === sa.depth) {
                return sm.cx > Math.min(sa.cx, sb.cx) && sm.cx < Math.max(sa.cx, sb.cx);
              }
              if (sameCx && sm.cx === sa.cx) {
                return sm.depth > Math.min(sa.depth, sb.depth) && sm.depth < Math.max(sa.depth, sb.depth);
              }
              return false;
            });
            if (hasBetween) continue;
            drawBrassTrack(pts[a].x, pts[a].y, pts[b].x, pts[b].y, 5.5, isSelected);
          }
        }
      }

      // Draw clickable brass detent stops
      for (let s = 0; s < stops.length; s++) {
        const p = pts[s];
        const isCurrent = lampStates[i].stopIndex === s;
        const isHovered =
          this.hoveredHit &&
          this.hoveredHit.type === "stop" &&
          this.hoveredHit.lampIndex === i &&
          this.hoveredHit.stopIndex === s;

        ctx.beginPath();
        ctx.arc(p.x, p.y, isHovered ? 8.5 : 6.2, 0, Math.PI * 2);
        ctx.fillStyle = isCurrent ? accent : isHovered ? "#f4d08a" : "#241b15";
        ctx.fill();
        ctx.lineWidth = 1.9;
        ctx.strokeStyle = isSelected || isHovered ? "#f1cb7d" : "#8f7148";
        ctx.stroke();

        // Depth zoom tag (offset cleanly to the left of the rail/carriage!)
        if (uniqueDepths.length > 1) {
          const isLeftmostAtDepth = stops.every(
            (other) => other.depth !== stops[s].depth || other.cx >= stops[s].cx
          );
          if (isLeftmostAtDepth) {
            const labelX = isComboGantry
              ? Math.min(...pts.map((pt) => pt.x)) - 26
              : p.x - 28;
            ctx.fillStyle = isSelected ? "rgba(253, 230, 138, 0.90)" : "rgba(210, 190, 158, 0.62)";
            ctx.font = "600 10px 'Inter', system-ui, sans-serif";
            ctx.textAlign = "right";
            ctx.textBaseline = "middle";
            ctx.fillText(DEPTH_SHORT[stops[s].depth], labelX, p.y);
          }
        }
      }
    }
    ctx.restore();
  }

  _drawVolumetricBeams(ctx, evaluation, beamIntensity, time) {
    ctx.save();
    ctx.globalCompositeOperation = "lighter";

    for (const proj of evaluation.lampProjections) {
      if (!proj.active) continue;
      const vp = this.lampVisualPos[proj.lampIndex];
      if (!vp) continue;

      const [r, g, b] = LIGHT_RGB_VEC[proj.color];
      const lensX = vp.x;
      const lensY = vp.y - 26 * vp.scale;

      const tx1 = CYC.x + proj.x0 * CYC.subW;
      const tx2 = CYC.x + (proj.x0 + proj.projW) * CYC.subW;
      const ty1 = CYC.y + proj.y0 * CYC.subH;
      const ty2 = CYC.y + (proj.y0 + proj.projH) * CYC.subH;
      const tcx = (tx1 + tx2) / 2;
      const tcy = (ty1 + ty2) / 2;

      const pulse = 0.94 + 0.06 * Math.sin(time * 2.1 + proj.lampIndex * 1.7);
      const grad = ctx.createLinearGradient(lensX, lensY, tcx, tcy);
      grad.addColorStop(0, `rgba(${r}, ${g}, ${b}, ${0.30 * beamIntensity * pulse})`);
      grad.addColorStop(0.55, `rgba(${r}, ${g}, ${b}, ${0.10 * beamIntensity * pulse})`);
      grad.addColorStop(1, `rgba(${r}, ${g}, ${b}, ${0.03 * beamIntensity * pulse})`);

      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.moveTo(lensX - 11 * vp.scale, lensY);
      ctx.lineTo(tx1, ty2);
      ctx.lineTo(tx1, ty1);
      ctx.lineTo(tx2, ty1);
      ctx.lineTo(tx2, ty2);
      ctx.lineTo(lensX + 11 * vp.scale, lensY);
      ctx.closePath();
      ctx.fill();
    }

    ctx.restore();
  }

  _drawDust(ctx, beamIntensity, time) {
    if (beamIntensity < 0.05) return;
    ctx.save();
    ctx.globalCompositeOperation = "lighter";
    for (const d of this.dust) {
      const shimmer = 0.25 + 0.45 * (0.5 + 0.5 * Math.sin(time * 2.4 + d.phase));
      ctx.fillStyle = `rgba(255, 232, 185, ${shimmer * 0.26 * beamIntensity})`;
      ctx.beginPath();
      ctx.arc(d.x, d.y, d.r, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }

  _drawSpotlight(ctx, level, idx, lampState, proj, isSelected, beamIntensity) {
    const vp = this.lampVisualPos[idx];
    if (!vp) return;
    const s = vp.scale;
    const x = vp.x;
    const y = vp.y;
    const colHex = LIGHT_HEX[proj.color] || "#888";
    const [cr, cg, cb] = LIGHT_RGB_VEC[proj.color] || [120, 120, 120];
    const isLit = proj.active && beamIntensity > 0.1;

    const targetX = CYC.x + (proj.x0 + proj.projW / 2) * CYC.subW;
    const targetY = CYC.y + (proj.y0 + proj.projH / 2) * CYC.subH;
    const aimAngle = Math.atan2(targetX - x, y - targetY) * 0.52;

    ctx.save();
    ctx.translate(x, y);

    if (isSelected) {
      ctx.save();
      ctx.strokeStyle = colHex;
      ctx.globalAlpha = 0.72;
      ctx.lineWidth = 2.2;
      ctx.beginPath();
      ctx.ellipse(0, 3 * s, 27 * s, 10 * s, 0, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }

    ctx.fillStyle = "rgba(0, 0, 0, 0.56)";
    ctx.beginPath();
    ctx.ellipse(0, 4 * s, 21 * s, 7.5 * s, 0, 0, Math.PI * 2);
    ctx.fill();

    // Brass rail carriage
    ctx.fillStyle = "#3a2e22";
    ctx.strokeStyle = isSelected ? "#f5cf7f" : "#9c7b4a";
    ctx.lineWidth = 1.6;
    this._roundRect(ctx, -15 * s, -4 * s, 30 * s, 8.5 * s, 4 * s);
    ctx.fill();
    ctx.stroke();

    // Swiveling brass yoke & vintage ellipsoidal housing
    ctx.save();
    ctx.translate(0, -6 * s);
    ctx.rotate(aimAngle);

    ctx.strokeStyle = "#c99e57";
    ctx.lineWidth = 2.8 * s;
    ctx.beginPath();
    ctx.moveTo(-13 * s, 0);
    ctx.lineTo(-13 * s, -15 * s);
    ctx.moveTo(13 * s, 0);
    ctx.lineTo(13 * s, -15 * s);
    ctx.stroke();

    const bodyGrad = ctx.createLinearGradient(-12 * s, 0, 12 * s, 0);
    bodyGrad.addColorStop(0, "#141219");
    bodyGrad.addColorStop(0.45, "#2f2a39");
    bodyGrad.addColorStop(1, "#0f0d14");
    ctx.fillStyle = bodyGrad;
    ctx.strokeStyle = isSelected ? "#f4d08a" : "#625447";
    ctx.lineWidth = 1.4;
    this._roundRect(ctx, -12.5 * s, -27 * s, 25 * s, 23 * s, 5 * s);
    ctx.fill();
    ctx.stroke();

    ctx.strokeStyle = "rgba(255, 230, 190, 0.16)";
    ctx.lineWidth = 1;
    for (const fy of [-9, -13, -17]) {
      ctx.beginPath();
      ctx.moveTo(-9 * s, fy * s);
      ctx.lineTo(9 * s, fy * s);
      ctx.stroke();
    }

    ctx.save();
    if (isLit) {
      ctx.shadowColor = colHex;
      ctx.shadowBlur = 16;
    }
    ctx.fillStyle = isLit
      ? colHex
      : `rgba(${Math.round(cr * 0.25)}, ${Math.round(cg * 0.25)}, ${Math.round(cb * 0.25)}, 0.9)`;
    ctx.beginPath();
    ctx.ellipse(0, -27 * s, 11 * s, 4.3 * s, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    // Physical gel plates & gobo holder slot indicator in front of lens
    const gelMap = {};
    for (const g of level.gels || []) gelMap[g.id] = g.color;
    const filledGels = (lampState.gels || []).filter((id) => id && gelMap[id]);
    if (filledGels.length > 0) {
      for (let gIdx = 0; gIdx < filledGels.length; gIdx++) {
        const gHex = LIGHT_HEX[gelMap[filledGels[gIdx]]] || "#fff";
        ctx.fillStyle = gHex;
        ctx.globalAlpha = 0.72;
        this._roundRect(ctx, -10.5 * s, (-31.5 - gIdx * 3.5) * s, 21 * s, 3 * s, 1.2 * s);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
    }

    const filledSlots = lampState.slots.filter(Boolean).length;
    if (filledSlots > 0) {
      const slotY = filledGels.length > 0 ? -38.5 : -35;
      ctx.fillStyle = "#1b1622";
      ctx.strokeStyle = "#d9ad5b";
      ctx.lineWidth = 1.2;
      this._roundRect(ctx, -11.5 * s, slotY * s, 23 * s, 6 * s, 2 * s);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = isLit ? colHex : "#8f7148";
      for (let k = 0; k < filledSlots; k++) {
        ctx.fillRect((-6.5 + k * 8.5) * s, (slotY + 1.5) * s, 5.5 * s, 3 * s);
      }
    }

    ctx.restore();

    // Lamp number badge
    ctx.fillStyle = isSelected ? "#f5cf7f" : "#1f1926";
    ctx.strokeStyle = proj.color === 0 ? "#ef4444" : colHex;
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    ctx.arc(0, 13.5 * s, 9 * s, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = isSelected ? "#120d16" : "#f5efe6";
    ctx.font = `700 ${Math.round(10.5 * s)}px 'Inter', system-ui, sans-serif`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(String(idx + 1), 0, 14 * s);

    if (!lampState.on || proj.color === 0) {
      const blocked = lampState.on && proj.color === 0;
      ctx.fillStyle = "rgba(18, 14, 24, 0.92)";
      ctx.strokeStyle = blocked ? "#f59e0b" : "#ef4444";
      ctx.lineWidth = 1;
      const bw = blocked ? 48 : 32;
      this._roundRect(ctx, -(bw / 2) * s, -18 * s, bw * s, 13 * s, 4 * s);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = blocked ? "#fde68a" : "#fca5a5";
      ctx.font = `700 ${Math.round(8.2 * s)}px 'Inter', system-ui, sans-serif`;
      ctx.fillText(blocked ? "BLOCKED" : "OFF", 0, -11 * s);
    }

    ctx.restore();
  }

  /**
   * Realistic multi-fold crimson velvet curtains with animated open/close,
   * golden braided tie-back ropes, hanging gold bullion tassels, and tasseled valance.
   */
  _drawProsceniumCurtains(ctx, time) {
    ctx.save();
    const closed = this.curtainClosed; // 0 = open on wings, 1 = meeting at center (STAGE_W / 2)
    const openEdge = 78;
    const halfW = STAGE_W / 2 + 6;
    const curW = lerp(openEdge, halfW, closed);

    const drawSideCurtain = (isLeft) => {
      const tieY = 395;
      // Waist pinch softens cleanly as curtain closes across center
      const pinch = (1 - closed) * 24;
      const sway = Math.sin(time * 0.9 + (isLeft ? 0 : 1.7)) * 1.6 * (1 - closed * 0.6);

      const xInnerTop = isLeft ? curW + 12 : STAGE_W - curW - 12;
      const xInnerTie = isLeft ? curW - pinch + sway : STAGE_W - curW + pinch + sway;
      const xInnerBot = isLeft ? curW + 6 + sway * 1.4 : STAGE_W - curW - 6 + sway * 1.4;
      const xOuter = isLeft ? 0 : STAGE_W;

      ctx.save();
      // Define realistic draped curtain silhouette
      ctx.beginPath();
      ctx.moveTo(xOuter, 0);
      ctx.lineTo(xInnerTop, 0);
      ctx.bezierCurveTo(
        xInnerTop - (isLeft ? 4 : -4),
        165,
        xInnerTie + (isLeft ? 8 : -8),
        tieY - 85,
        xInnerTie,
        tieY
      );
      ctx.bezierCurveTo(
        xInnerTie + (isLeft ? 10 : -10),
        tieY + 95,
        xInnerBot + (isLeft ? 4 : -4),
        STAGE_H - 90,
        xInnerBot,
        STAGE_H
      );
      ctx.lineTo(xOuter, STAGE_H);
      ctx.closePath();

      // Drop shadow cast onto stage by heavy velvet curtain
      ctx.shadowColor = "rgba(0, 0, 0, 0.78)";
      ctx.shadowBlur = 22;
      ctx.shadowOffsetX = isLeft ? 10 : -10;
      ctx.fillStyle = "#3c0613";
      ctx.fill();
      ctx.shadowColor = "transparent";

      ctx.clip();

      // Multi-pleat realistic velvet lighting folds
      const folds = Math.max(5, Math.round(curW / 32));
      for (let f = 0; f < folds; f++) {
        const t0 = f / folds;
        const t1 = (f + 1) / folds;
        const fx0 = isLeft ? t0 * (curW + 18) : STAGE_W - t1 * (curW + 18);
        const fw = (curW + 18) / folds + 1;

        const fg = ctx.createLinearGradient(fx0, 0, fx0 + fw, 0);
        fg.addColorStop(0.0, "#1e0309");
        fg.addColorStop(0.24, "#5d0b1f");
        fg.addColorStop(0.46, "#8c1532"); // specular velvet sheen ridge
        fg.addColorStop(0.68, "#4c0819");
        fg.addColorStop(1.0, "#180207");

        ctx.fillStyle = fg;
        ctx.fillRect(fx0, 0, fw, STAGE_H);
      }

      // Vertical depth vignette (darker at very top under valance & near floor)
      const vShade = ctx.createLinearGradient(0, 0, 0, STAGE_H);
      vShade.addColorStop(0, "rgba(0, 0, 0, 0.58)");
      vShade.addColorStop(0.18, "rgba(255, 190, 140, 0.04)");
      vShade.addColorStop(0.75, "rgba(0, 0, 0, 0.08)");
      vShade.addColorStop(1, "rgba(0, 0, 0, 0.52)");
      ctx.fillStyle = vShade;
      ctx.fillRect(0, 0, STAGE_W, STAGE_H);
      ctx.restore();

      // Golden ornamental trim braid along inner curtain edge
      ctx.save();
      ctx.strokeStyle = "#d9a94e";
      ctx.lineWidth = 2.6;
      ctx.beginPath();
      ctx.moveTo(xInnerTop, 0);
      ctx.bezierCurveTo(
        xInnerTop - (isLeft ? 4 : -4),
        165,
        xInnerTie + (isLeft ? 8 : -8),
        tieY - 85,
        xInnerTie,
        tieY
      );
      ctx.bezierCurveTo(
        xInnerTie + (isLeft ? 10 : -10),
        tieY + 95,
        xInnerBot + (isLeft ? 4 : -4),
        STAGE_H - 90,
        xInnerBot,
        STAGE_H
      );
      ctx.stroke();

      // Golden braided tie-back rope + hanging gold tassel (visible as curtains open!)
      const ropeVis = Math.max(0, 1 - closed * 1.45);
      if (ropeVis > 0.02) {
        ctx.globalAlpha = ropeVis;
        const anchorX = isLeft ? 4 : STAGE_W - 4;
        const anchorY = tieY - 12;
        const knotX = xInnerTie + (isLeft ? -2 : 2);
        const knotY = tieY + 2;

        // Braided gold rope loop wrapping the gathered velvet
        ctx.strokeStyle = "#8a601b";
        ctx.lineWidth = 7.5;
        ctx.lineCap = "round";
        ctx.beginPath();
        ctx.moveTo(anchorX, anchorY);
        ctx.quadraticCurveTo((anchorX + knotX) / 2, tieY + 22, knotX, knotY);
        ctx.stroke();

        ctx.strokeStyle = "#f2ca6e";
        ctx.lineWidth = 4.2;
        ctx.setLineDash([5, 4]);
        ctx.beginPath();
        ctx.moveTo(anchorX, anchorY);
        ctx.quadraticCurveTo((anchorX + knotX) / 2, tieY + 22, knotX, knotY);
        ctx.stroke();
        ctx.setLineDash([]);

        // Hanging gold bullion tassel
        this._drawGoldTassel(ctx, knotX, knotY + 4, 1.0, sway * 0.5);
      }
      ctx.restore();
    };

    drawSideCurtain(true);
    drawSideCurtain(false);

    // Subtle golden crest seam when curtains are nearly closed
    if (closed > 0.72) {
      const a = (closed - 0.72) / 0.28;
      ctx.save();
      ctx.globalAlpha = a * 0.88;
      ctx.fillStyle = "rgba(18, 8, 14, 0.65)";
      ctx.strokeStyle = "#e8be66";
      ctx.lineWidth = 1.6;
      this._roundRect(ctx, STAGE_W / 2 - 120, STAGE_H / 2 - 34, 240, 68, 34);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = "#fae0a8";
      ctx.font = "600 20px Georgia, 'Times New Roman', serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText("✦  GOBO & GEL  ✦", STAGE_W / 2, STAGE_H / 2 - 4);
      ctx.fillStyle = "rgba(235, 200, 140, 0.78)";
      ctx.font = "600 10px 'Inter', system-ui, sans-serif";
      ctx.fillText("PLACES, PLEASE", STAGE_W / 2, STAGE_H / 2 + 16);
      ctx.restore();
    }

    // Grand scalloped crimson velvet valance across the top with hanging golden tassels
    const scallops = 10;
    const sw = STAGE_W / scallops;
    const valGrad = ctx.createLinearGradient(0, 0, 0, 34);
    valGrad.addColorStop(0, "#1c0308");
    valGrad.addColorStop(0.55, "#6b0e24");
    valGrad.addColorStop(1, "#330510");

    ctx.save();
    ctx.shadowColor = "rgba(0, 0, 0, 0.72)";
    ctx.shadowBlur = 14;
    ctx.shadowOffsetY = 5;
    ctx.fillStyle = valGrad;
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.lineTo(STAGE_W, 0);
    ctx.lineTo(STAGE_W, 20);
    for (let i = scallops; i > 0; i--) {
      const sx2 = i * sw;
      const sx1 = (i - 1) * sw;
      ctx.quadraticCurveTo((sx1 + sx2) / 2, 36, sx1, 20);
    }
    ctx.closePath();
    ctx.fill();
    ctx.restore();

    // Gold braided valance fringe & mini tassels at each scallop cusp
    ctx.strokeStyle = "#e6bc64";
    ctx.lineWidth = 2;
    ctx.beginPath();
    for (let i = 0; i < scallops; i++) {
      const sx1 = i * sw;
      const sx2 = (i + 1) * sw;
      if (i === 0) ctx.moveTo(sx1, 20);
      ctx.quadraticCurveTo((sx1 + sx2) / 2, 36, sx2, 20);
    }
    ctx.stroke();

    for (let i = 1; i < scallops; i++) {
      this._drawGoldTassel(ctx, i * sw, 21, 0.48, 0);
    }

    // Warm golden footlight scallop glow along bottom edge of stage apron
    if (closed < 0.8) {
      const flAlpha = 1 - closed;
      for (let i = 0; i < 7; i++) {
        const fx = 160 + i * 146;
        const fy = STAGE_H - 2;
        const fg = ctx.createRadialGradient(fx, fy, 2, fx, fy, 42);
        fg.addColorStop(0, `rgba(255, 204, 120, ${0.24 * flAlpha})`);
        fg.addColorStop(1, "rgba(255, 204, 120, 0)");
        ctx.fillStyle = fg;
        ctx.beginPath();
        ctx.arc(fx, fy, 42, Math.PI, 0);
        ctx.fill();
      }
    }

    ctx.restore();
  }

  _drawGoldTassel(ctx, x, y, s = 1.0, sway = 0) {
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(sway * 0.04);

    // Ornate knotted gold bead crown
    const knotGrad = ctx.createRadialGradient(-1.5 * s, 2 * s, 1, 0, 4 * s, 7 * s);
    knotGrad.addColorStop(0, "#fff2b8");
    knotGrad.addColorStop(0.55, "#d49b3c");
    knotGrad.addColorStop(1, "#70490f");
    ctx.fillStyle = knotGrad;
    ctx.beginPath();
    ctx.arc(0, 4 * s, 5.8 * s, 0, Math.PI * 2);
    ctx.fill();

    // Collar band
    ctx.fillStyle = "#f4cf75";
    ctx.fillRect(-4.5 * s, 9 * s, 9 * s, 3 * s);

    // Tassel fringe skirt
    const skirtGrad = ctx.createLinearGradient(0, 12 * s, 0, 38 * s);
    skirtGrad.addColorStop(0, "#e6b653");
    skirtGrad.addColorStop(0.6, "#b88227");
    skirtGrad.addColorStop(1, "#7a5111");
    ctx.fillStyle = skirtGrad;
    ctx.beginPath();
    ctx.moveTo(-4.5 * s, 12 * s);
    ctx.lineTo(4.5 * s, 12 * s);
    ctx.lineTo(9.5 * s, 36 * s);
    ctx.quadraticCurveTo(0, 40 * s, -9.5 * s, 36 * s);
    ctx.closePath();
    ctx.fill();

    // Individual shimmer strands
    ctx.strokeStyle = "rgba(255, 240, 180, 0.45)";
    ctx.lineWidth = Math.max(0.7, 1 * s);
    for (const dx of [-5, -2, 1.5, 4.5]) {
      ctx.beginPath();
      ctx.moveTo(dx * 0.55 * s, 13 * s);
      ctx.lineTo(dx * s, 35 * s);
      ctx.stroke();
    }

    ctx.restore();
  }

  _roundRect(ctx, x, y, w, h, r) {
    const rr = Math.min(r, w / 2, h / 2);
    ctx.beginPath();
    ctx.moveTo(x + rr, y);
    ctx.arcTo(x + w, y, x + w, y + h, rr);
    ctx.arcTo(x + w, y + h, x, y + h, rr);
    ctx.arcTo(x, y + h, x, y, rr);
    ctx.arcTo(x, y, x + w, y, rr);
    ctx.closePath();
  }
}
