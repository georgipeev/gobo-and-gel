/**
 * Main controller for Gobo & Gel.
 * Wires together FastAPI level/progress APIs, the 2.5D TheaterRenderer
 * (with animated curtain open/close transitions), BoothUI console,
 * TheaterAudio, canvas rail dragging, and keyboard shortcuts.
 */

import {
  evaluateStage,
  cloneLampStates,
  applyRotateCW,
  applyFlipH,
  applyFlipV,
} from "./engine.js";
import { TheaterRenderer } from "./renderer.js";
import { BoothUI } from "./ui.js";
import { TheaterAudio } from "./audio.js";

function calculateCueScore(moves, parMoves) {
  if (moves <= parMoves) return 1000 + (parMoves - moves) * 50;
  return Math.max(250, 1000 - (moves - parMoves) * 35);
}

function qualifiesForHighScores(candidate, existing, maxEntries = 10) {
  if (existing.length < maxEntries) return true;
  const last = existing[existing.length - 1];
  if (candidate.score !== last.score) return candidate.score > last.score;
  if (candidate.total_moves !== last.total_moves) return candidate.total_moves < last.total_moves;
  return candidate.time_seconds < last.time_seconds;
}

class GoboAndGelApp {
  constructor() {
    this.levels = [];
    this.mode = "standard"; // "standard" (linear + highscores) | "explore" (free jump, no highscores)
    this.sessionSolved = {}; // Per-session map: levelId -> { moves, score, seconds }
    this.finaleRecorded = false;
    this.currentLevelIdx = 0;
    this.lampStates = [];
    this.undoStack = [];
    this.moves = 0;

    this.selectedLamp = 0;
    this.selectedSlot = 0;
    this.workLightsToggled = false;
    this.workLightsHeld = false;

    this.solved = false;
    this.solveTimer = null;
    this.isTransitioning = false;
    this.curtainChoice = 1; // 0 = Replay Cue (Explore), 1 = Next Cue (default)
    this.cueStartTime = performance.now();
    this.lastCueScore = null;
    this.pendingFinaleSummary = null;

    this.dragState = null;
    this.lastTime = performance.now();
    this.elapsed = 0;

    this.canvas = document.getElementById("stageCanvas");
    this.renderer = new TheaterRenderer(this.canvas);
    this.audio = new TheaterAudio();
    this.ui = new BoothUI({
      onSetMode: (mode) => this.setMode(mode),
      onPrevCue: () => {
        if (this.mode === "explore") this.transitionToCue(this.currentLevelIdx - 1);
      },
      onNextCue: () => this.handleNextCue(),
      onSelectCue: (idx) => {
        if (this.mode === "explore") this.transitionToCue(idx);
      },
      onStartNewStandardRun: () => this.startNewStandardRun(),
      onOpenHighscores: () => this.openHighscores(),
      onSubmitHighscore: (name) => this.submitHighscore(name),
      onSelectLamp: (li) => this.selectLamp(li),
      onSelectSlot: (li, si) => this.selectSlot(li, si),
      onToggleLamp: (li) => this.toggleLamp(li),
      onStepLamp: (li, dx, dd) => this.stepLamp(li, dx, dd),
      onPlaceGobo: (gid, li, si) => this.placeGobo(gid, li, si),
      onMoveSlotGobo: (fromL, fromS, toL, toS) => this.moveSlotGobo(fromL, fromS, toL, toS),
      onQuickSlotGobo: (gid) => this.quickSlotGobo(gid),
      onTransformGobo: (li, si, op) => this.transformGobo(li, si, op),
      onRemoveGobo: (li, si) => this.removeGobo(li, si),
      onPlaceGel: (gid, li, gi) => this.placeGel(gid, li, gi),
      onMoveSlotGel: (fromL, fromG, toL, toG) => this.moveSlotGel(fromL, fromG, toL, toG),
      onQuickSlotGel: (gid) => this.quickSlotGel(gid),
      onRemoveGel: (li, gi) => this.removeGel(li, gi),
      onToggleWorkLights: () => this.toggleWorkLights(),
      onSetPeekTarget: (held) => this.setPeekTarget(held),
      onUndo: () => this.undo(),
      onReset: () => this.resetCue(),
      onToggleMute: () => this.toggleMute(),
      onUiRefresh: () => this.refreshUI(),
    });

    this._bindCanvasInput();
    this._bindKeyboard();
    this._bindAudioUnlock();
    this.init();
  }

  get level() {
    return this.levels[this.currentLevelIdx] || null;
  }

  get workLights() {
    return this.workLightsToggled || this.workLightsHeld;
  }

  async init() {
    try {
      const lvRes = await fetch("api/levels");
      const lvData = await lvRes.json();
      this.levels = lvData.levels || [];
      // Shuffle each cue's Gobo Case & Gel Folio order so tray positions never hint at lamp assignments
      const shuffleInPlace = (arr) => {
        if (!Array.isArray(arr) || arr.length <= 1) return;
        for (let i = arr.length - 1; i > 0; i--) {
          const j = Math.floor(Math.random() * (i + 1));
          [arr[i], arr[j]] = [arr[j], arr[i]];
        }
      };
      for (const lv of this.levels) {
        shuffleInPlace(lv.gobos);
        shuffleInPlace(lv.gels);
      }
      for (const lv of this.levels) {
        this.renderer.preloadBackdrop(lv.backdrop);
      }
      if (this.levels.length > 0) {
        // Start every session in Standard Mode on Cue 1 with curtains closed, then draw open!
        this.mode = "standard";
        this.sessionSolved = {};
        this.finaleRecorded = false;
        this.renderer.curtainClosed = 1.0;
        this.loadCue(0);
        this.isTransitioning = true;
        this.renderer.animateCurtains(0.0, 1.15, 0.28, () => {
          this.isTransitioning = false;
        });
      }
    } catch (err) {
      console.error("Failed to load Gobo & Gel data:", err);
    }
    requestAnimationFrame((t) => this._loop(t));
  }

  /** Switch between Standard (linear + High Scores) and Explore (any cue, no High Scores). */
  setMode(nextMode) {
    if (nextMode !== "standard" && nextMode !== "explore") return;
    if (this.mode === nextMode || this.isTransitioning) return;

    this.ui.closeModals();
    if (nextMode === "standard") {
      // Switching from Exploration -> Standard resets per-session progress & returns cleanly to Cue 1
      this.startNewStandardRun();
    } else {
      // Switching from Standard -> Exploration unlocks free Playbill navigation (no High Scores)
      this.mode = "explore";
      this.pendingFinaleSummary = null;
      this.audio.playSfx("switch");
      this.refreshUI();
    }
  }

  startNewStandardRun() {
    if (this.isTransitioning || this.levels.length === 0) return;
    this.mode = "standard";
    this.sessionSolved = {};
    this.finaleRecorded = false;
    this.pendingFinaleSummary = null;
    this.transitionToCue(0, true);
  }

  handleNextCue() {
    if (this.mode === "standard") {
      if (!this.solved) return;
      if (this.currentLevelIdx >= this.levels.length - 1) {
        this.startNewStandardRun();
      } else {
        this.transitionToCue(this.currentLevelIdx + 1, true);
      }
    } else {
      this.transitionToCue((this.currentLevelIdx + 1) % this.levels.length, true);
    }
  }

  /** Smooth theatrical curtain close -> swap cue -> curtain open transition. */
  transitionToCue(targetIdx, force = false) {
    if (this.isTransitioning) return;
    if (targetIdx < 0 || targetIdx >= this.levels.length) return;
    if (!force && this.mode === "standard") return;

    if (this.solveTimer) {
      clearTimeout(this.solveTimer);
      this.solveTimer = null;
    }

    this.isTransitioning = true;
    this.ui.setDropdownOpen(false);
    this.ui.renderCurtainBanner(this.mode, this.level, this.moves, false, false);
    this.audio.playSfx("blackout");

    this.renderer.animateCurtains(1.0, 0.68, 0, () => {
      this.loadCue(targetIdx);
      this.renderer.animateCurtains(0.0, 0.92, 0.22, () => {
        this.isTransitioning = false;
      });
    });
  }

  loadCue(idx) {
    if (idx < 0 || idx >= this.levels.length) return;
    if (this.solveTimer) {
      clearTimeout(this.solveTimer);
      this.solveTimer = null;
    }
    this.currentLevelIdx = idx;
    this.lampStates = cloneLampStates(this.level.initialState);
    this.undoStack = [];
    this.moves = 0;
    this.selectedLamp = 0;
    this.selectedSlot = 0;
    this.workLightsToggled = false;
    this.workLightsHeld = false;
    this.solved = false;
    this.cueStartTime = performance.now();
    this.lastCueScore = null;
    this.ui.clearPickedGobo();

    this.renderer.resetForLevel(this.level, this.lampStates);
    this.audio.setMusic(this.level.music);
    this.evaluateAndRefresh(false);
  }

  resetCue() {
    if (!this.level || this.isTransitioning) return;
    this.audio.playSfx("switch");
    this.loadCue(this.currentLevelIdx);
  }

  _pushUndo() {
    this.undoStack.push(cloneLampStates(this.lampStates));
    if (this.undoStack.length > 60) this.undoStack.shift();
  }

  undo() {
    if (this.undoStack.length === 0 || this.solved || this.isTransitioning) return;
    this.lampStates = this.undoStack.pop();
    this.moves = Math.max(0, this.moves - 1);
    this.audio.playSfx("switch");
    this.evaluateAndRefresh(false);
  }

  selectLamp(li) {
    if (!this.level || li < 0 || li >= this.level.lamps.length) return;
    this.selectedLamp = li;
    if (this.selectedSlot >= this.level.lamps[li].goboSlots) {
      this.selectedSlot = 0;
    }
    this.refreshUI();
  }

  selectSlot(li, si) {
    this.selectedLamp = li;
    this.selectedSlot = si;
    this.refreshUI();
  }

  cycleSlot(dir) {
    if (!this.level) return;
    const count = this.level.lamps[this.selectedLamp].goboSlots;
    if (count <= 1) return;
    this.selectedSlot = ((this.selectedSlot + dir) % count + count) % count;
    this.audio.playSfx("switch");
    this.refreshUI();
  }

  toggleLamp(li) {
    if (!this.level || this.solved || this.isTransitioning) return;
    this.selectedLamp = li;
    this._pushUndo();
    this.lampStates[li].on = !this.lampStates[li].on;
    this.audio.playSfx("switch");
    this.evaluateAndRefresh(true);
  }

  toggleWorkLights() {
    if (this.isTransitioning) return;
    this.workLightsToggled = !this.workLightsToggled;
    this.audio.playSfx("blackout");
    this.refreshUI();
  }

  setPeekTarget(held) {
    if (this.isTransitioning || this.solved) {
      if (this.workLightsHeld) {
        this.workLightsHeld = false;
        this.refreshUI();
      }
      return;
    }
    const want = !!held;
    if (this.workLightsHeld === want) return;
    this.workLightsHeld = want;
    this.audio.playSfx("blackout");
    this.refreshUI();
  }

  toggleMute() {
    this.audio.toggleMute();
    this.refreshUI();
  }

  stepLamp(li, dxDir, depthDir) {
    if (!this.level || this.solved || this.isTransitioning) return;
    this.selectedLamp = li;
    const lamp = this.level.lamps[li];
    const stops = lamp.stops;
    const cur = stops[this.lampStates[li].stopIndex];
    let targetIdx = -1;

    if (dxDir !== 0) {
      const sameDepth = stops
        .map((s, idx) => ({ s, idx }))
        .filter(({ s }) => s.depth === cur.depth && (dxDir > 0 ? s.cx > cur.cx : s.cx < cur.cx))
        .sort((a, b) => Math.abs(a.s.cx - cur.cx) - Math.abs(b.s.cx - cur.cx));
      if (sameDepth.length > 0) {
        targetIdx = sameDepth[0].idx;
      }
    } else if (depthDir !== 0) {
      const wantDepth = cur.depth + depthDir;
      const atDepth = stops
        .map((s, idx) => ({ s, idx }))
        .filter(({ s }) => s.depth === wantDepth)
        .sort((a, b) => Math.abs(a.s.cx - cur.cx) - Math.abs(b.s.cx - cur.cx));
      if (atDepth.length > 0) {
        targetIdx = atDepth[0].idx;
      }
    }

    if (targetIdx >= 0 && targetIdx !== this.lampStates[li].stopIndex) {
      this._pushUndo();
      this.lampStates[li].stopIndex = targetIdx;
      this.moves += 1;
      this.audio.playSfx("rail");
      this.evaluateAndRefresh(true);
    }
  }

  _removeGoboEverywhere(goboId) {
    for (const st of this.lampStates) {
      for (let s = 0; s < st.slots.length; s++) {
        if (st.slots[s] && st.slots[s].goboId === goboId) {
          const prev = st.slots[s];
          st.slots[s] = null;
          return prev;
        }
      }
    }
    return null;
  }

  placeGobo(goboId, lampIdx, slotIdx) {
    if (!this.level || this.solved || this.isTransitioning) return;
    const gobo = this.level.gobos.find((g) => g.id === goboId);
    const lamp = this.level.lamps[lampIdx];
    if (!gobo || !lamp || gobo.size !== lamp.goboSize) return;

    this._pushUndo();
    const existing = this._removeGoboEverywhere(goboId);
    this.lampStates[lampIdx].slots[slotIdx] = existing
      ? { ...existing }
      : { goboId, rot: 0, flip: false };
    this.selectedLamp = lampIdx;
    this.selectedSlot = slotIdx;
    this.moves += 1;
    this.audio.playSfx("slot");
    this.evaluateAndRefresh(true);
  }

  moveSlotGobo(fromL, fromS, toL, toS) {
    if (!this.level || this.solved || this.isTransitioning) return;
    if (fromL === toL && fromS === toS) return;
    const src = this.lampStates[fromL].slots[fromS];
    if (!src) return;
    const dst = this.lampStates[toL].slots[toS];

    this._pushUndo();
    this.lampStates[toL].slots[toS] = { ...src };
    this.lampStates[fromL].slots[fromS] = dst ? { ...dst } : null;
    this.selectedLamp = toL;
    this.selectedSlot = toS;
    this.moves += 1;
    this.audio.playSfx("slot");
    this.evaluateAndRefresh(true);
  }

  quickSlotGobo(goboId) {
    if (!this.level || this.solved || this.isTransitioning) return;
    const li = this.selectedLamp;
    const slots = this.lampStates[li].slots;
    const emptyIdx = slots.findIndex((s) => s === null);
    const targetSlot = emptyIdx >= 0 ? emptyIdx : Math.min(this.selectedSlot, slots.length - 1);
    this.placeGobo(goboId, li, targetSlot);
  }

  transformGobo(li, si, op) {
    if (!this.level || this.solved || this.isTransitioning) return;
    const placed = this.lampStates[li].slots[si];
    if (!placed) return;

    this._pushUndo();
    if (op === "rot") {
      this.lampStates[li].slots[si] = applyRotateCW(placed);
    } else if (op === "flipH") {
      this.lampStates[li].slots[si] = applyFlipH(placed);
    } else if (op === "flipV") {
      this.lampStates[li].slots[si] = applyFlipV(placed);
    }
    this.selectedLamp = li;
    this.selectedSlot = si;
    this.moves += 1;
    this.audio.playSfx("flip");
    this.evaluateAndRefresh(true);
  }

  removeGobo(li, si) {
    if (!this.level || this.solved || this.isTransitioning) return;
    if (!this.lampStates[li].slots[si]) return;
    this._pushUndo();
    this.lampStates[li].slots[si] = null;
    this.selectedLamp = li;
    this.selectedSlot = si;
    this.moves += 1;
    this.audio.playSfx("switch");
    this.evaluateAndRefresh(true);
  }

  _removeGelEverywhere(gelId) {
    for (const st of this.lampStates) {
      if (!st.gels) continue;
      for (let g = 0; g < st.gels.length; g++) {
        if (st.gels[g] === gelId) {
          st.gels[g] = null;
          return gelId;
        }
      }
    }
    return null;
  }

  placeGel(gelId, lampIdx, gelSlotIdx) {
    if (!this.level || this.solved || this.isTransitioning) return;
    const lamp = this.level.lamps[lampIdx];
    if (!lamp || gelSlotIdx < 0 || gelSlotIdx >= (lamp.gelSlots || 0)) return;
    const valid = (this.level.gels || []).some((g) => g.id === gelId);
    if (!valid) return;

    this._pushUndo();
    this._removeGelEverywhere(gelId);
    if (!this.lampStates[lampIdx].gels) {
      this.lampStates[lampIdx].gels = Array(lamp.gelSlots).fill(null);
    }
    this.lampStates[lampIdx].gels[gelSlotIdx] = gelId;
    this.selectedLamp = lampIdx;
    this.moves += 1;
    this.audio.playSfx("slot");
    this.evaluateAndRefresh(true);
  }

  moveSlotGel(fromL, fromG, toL, toG) {
    if (!this.level || this.solved || this.isTransitioning) return;
    if (fromL === toL && fromG === toG) return;
    const src = (this.lampStates[fromL].gels || [])[fromG];
    if (!src) return;
    const dst = (this.lampStates[toL].gels || [])[toG] || null;

    this._pushUndo();
    this.lampStates[toL].gels[toG] = src;
    this.lampStates[fromL].gels[fromG] = dst;
    this.selectedLamp = toL;
    this.moves += 1;
    this.audio.playSfx("slot");
    this.evaluateAndRefresh(true);
  }

  quickSlotGel(gelId) {
    if (!this.level || this.solved || this.isTransitioning) return;
    const li = this.selectedLamp;
    const lamp = this.level.lamps[li];
    const maxSlots = lamp.gelSlots || 0;
    if (maxSlots <= 0) return;
    if (!this.lampStates[li].gels) {
      this.lampStates[li].gels = Array(maxSlots).fill(null);
    }
    const emptyIdx = this.lampStates[li].gels.findIndex((g) => !g);
    const targetSlot = emptyIdx >= 0 ? emptyIdx : 0;
    this.placeGel(gelId, li, targetSlot);
  }

  removeGel(li, gi) {
    if (!this.level || this.solved || this.isTransitioning) return;
    if (!this.lampStates[li].gels || !this.lampStates[li].gels[gi]) return;
    this._pushUndo();
    this.lampStates[li].gels[gi] = null;
    this.selectedLamp = li;
    this.moves += 1;
    this.audio.playSfx("switch");
    this.evaluateAndRefresh(true);
  }

  evaluateAndRefresh(allowAutoSolve) {
    if (!this.level) return;
    this.evaluation = evaluateStage(this.level, this.lampStates);
    this.refreshUI();

    if (this.solveTimer) {
      clearTimeout(this.solveTimer);
      this.solveTimer = null;
    }

    if (allowAutoSolve && !this.solved && this.evaluation.solved) {
      this.solveTimer = setTimeout(() => {
        if (!this.level || this.solved) return;
        const recheck = evaluateStage(this.level, this.lampStates);
        if (recheck.solved) {
          this._triggerCurtainUp();
        }
      }, 360);
    }
  }

  async _triggerCurtainUp() {
    this.solved = true;
    this.curtainChoice = 1; // Default to "Next Cue →"
    if (document.activeElement && typeof document.activeElement.blur === "function") {
      document.activeElement.blur();
    }
    this.workLightsToggled = false;
    this.workLightsHeld = false;
    this.renderer.triggerCelebration();
    this.audio.playSfx("curtain");

    const elapsedSec = Math.max(0.1, Number(((performance.now() - this.cueStartTime) / 1000).toFixed(1)));
    const cueScore = calculateCueScore(this.moves, this.level.parMoves);
    this.lastCueScore = cueScore;

    // Record per-session completion (preserve first solve in Standard mode for fair scoring)
    if (!this.sessionSolved[this.level.id] || this.mode === "explore") {
      this.sessionSolved[this.level.id] = {
        moves: this.moves,
        score: cueScore,
        seconds: elapsedSec,
      };
    }

    // Standard mode ONLY: completing Cue 12 for the first time in this run checks & records High Score!
    const isLastCue = this.currentLevelIdx === this.levels.length - 1;
    let showFinale = false;
    if (this.mode === "standard" && isLastCue && !this.finaleRecorded) {
      this.finaleRecorded = true;
      let totalScore = 0;
      let totalMoves = 0;
      let totalPar = 0;
      let totalTime = 0;
      for (const lv of this.levels) {
        totalPar += lv.parMoves;
        const rec = this.sessionSolved[lv.id];
        if (rec) {
          totalScore += rec.score;
          totalMoves += rec.moves;
          totalTime += rec.seconds;
        }
      }
      totalTime = Number(totalTime.toFixed(1));

      let existingScores = [];
      let maxEntries = 10;
      try {
        const res = await fetch("api/highscores");
        if (res.ok) {
          const data = await res.json();
          existingScores = data.scores || [];
          maxEntries = data.max_entries || 10;
        }
      } catch {
        // Fallback to empty board on network issue
      }

      const qualifies = qualifiesForHighScores(
        { score: totalScore, total_moves: totalMoves, time_seconds: totalTime },
        existingScores,
        maxEntries
      );
      this.pendingFinaleSummary = {
        total_score: totalScore,
        total_moves: totalMoves,
        total_par: totalPar,
        time_seconds: totalTime,
        qualifies,
        scores: existingScores,
      };
      showFinale = true;
    }

    this.refreshUI();
    if (showFinale && this.pendingFinaleSummary) {
      setTimeout(() => {
        if (this.pendingFinaleSummary) {
          this.ui.showFinaleModal(this.pendingFinaleSummary);
        }
      }, 950);
    }
  }

  async openHighscores() {
    try {
      const res = await fetch("api/highscores");
      const data = res.ok ? await res.json() : { scores: [] };
      this.ui.showHighscoresModal(data.scores || []);
    } catch {
      this.ui.showHighscoresModal([]);
    }
  }

  async submitHighscore(name) {
    const sum = this.pendingFinaleSummary;
    if (!sum) return;
    try {
      const res = await fetch("api/highscores", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name,
          score: sum.total_score,
          total_moves: sum.total_moves,
          time_seconds: sum.time_seconds,
        }),
      });
      if (res.ok) {
        const data = await res.json();
        this.pendingFinaleSummary = null;
        this.ui.updateFinaleAfterSubmit(data);
      }
    } catch {
      // Ignore network hiccup
    }
  }

  refreshUI() {
    if (!this.level || !this.evaluation) return;
    const isSolvedCue = !!this.sessionSolved[this.level.id];

    this.ui.renderModeAndAct(
      this.mode,
      this.level,
      this.currentLevelIdx,
      this.levels,
      this.sessionSolved,
      isSolvedCue || this.solved
    );
    this.ui.renderHeader(
      this.level,
      this.moves,
      this.workLights,
      this.undoStack.length > 0 && !this.solved,
      this.audio.muted,
      this.solved
    );
    this.ui.renderConsole(
      this.level,
      this.lampStates,
      this.evaluation,
      this.selectedLamp,
      this.selectedSlot
    );
    this.ui.renderCurtainBanner(
      this.mode,
      this.level,
      this.moves,
      this.currentLevelIdx === this.levels.length - 1,
      this.solved && !this.isTransitioning,
      this.curtainChoice,
      this.lastCueScore
    );
  }

  _bindCanvasInput() {
    this.canvas.addEventListener("pointerdown", (e) => {
      if (!this.level || this.isTransitioning) return;
      const { x, y } = this.renderer.clientToStage(e.clientX, e.clientY);
      const isTouch = e.pointerType === "touch" || e.pointerType === "pen";
      const hit = this.renderer.hitTest(this.level, this.lampStates, x, y, isTouch);
      if (!hit) return;

      if (hit.type === "lamp") {
        this.selectLamp(hit.lampIndex);
        if (!this.solved) {
          this.dragState = {
            lampIndex: hit.lampIndex,
            startStop: this.lampStates[hit.lampIndex].stopIndex,
            pushedUndo: false,
          };
          this.canvas.setPointerCapture(e.pointerId);
          this.canvas.style.cursor = "grabbing";
        }
      } else if (hit.type === "stop") {
        this.selectLamp(hit.lampIndex);
        if (!this.solved && this.lampStates[hit.lampIndex].stopIndex !== hit.stopIndex) {
          this._pushUndo();
          this.lampStates[hit.lampIndex].stopIndex = hit.stopIndex;
          this.moves += 1;
          this.audio.playSfx("rail");
          this.evaluateAndRefresh(true);
        }
      }
    });

    this.canvas.addEventListener("pointermove", (e) => {
      if (!this.level) return;
      const { x, y } = this.renderer.clientToStage(e.clientX, e.clientY);

      if (this.dragState) {
        const li = this.dragState.lampIndex;
        const nearest = this.renderer.nearestStopForLamp(this.level, li, x, y);
        if (nearest !== this.lampStates[li].stopIndex) {
          if (!this.dragState.pushedUndo) {
            this._pushUndo();
            this.dragState.pushedUndo = true;
            this.moves += 1;
          }
          this.lampStates[li].stopIndex = nearest;
          this.audio.playSfx("rail");
          this.evaluateAndRefresh(true);
        }
        return;
      }

      const hit = this.renderer.hitTest(this.level, this.lampStates, x, y);
      this.renderer.hoveredHit = hit;
      this.canvas.style.cursor = hit
        ? hit.type === "lamp"
          ? "grab"
          : "pointer"
        : "default";
    });

    const endDrag = () => {
      if (this.dragState) {
        this.dragState = null;
        this.canvas.style.cursor = "default";
      }
    };
    this.canvas.addEventListener("pointerup", endDrag);
    this.canvas.addEventListener("pointercancel", endDrag);
  }

  _bindKeyboard() {
    window.addEventListener("keydown", (e) => {
      if (!this.level) return;
      if (e.target && ["INPUT", "TEXTAREA"].includes(e.target.tagName)) return;

      if (e.key === "Escape") {
        this.ui.closeModals();
        return;
      }

      // Mute / Unmute Music & SFX shortcut ('M')
      if (e.key.toLowerCase() === "m" && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault();
        this.toggleMute();
        return;
      }

      if (this.ui.isAnyModalOpen()) return;

      // Curtain Up! dialog keyboard navigation (Arrow keys to cycle in Explore mode, Enter to confirm)
      if (this.solved && !this.isTransitioning) {
        if (this.mode === "explore" && ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) {
          e.preventDefault();
          this.curtainChoice = this.curtainChoice === 1 ? 0 : 1;
          this.audio.playSfx("switch");
          this.refreshUI();
          return;
        }
        if (e.key === "Enter") {
          e.preventDefault();
          if (this.mode === "explore" && this.curtainChoice === 0) {
            this.resetCue();
          } else {
            this.handleNextCue();
          }
          return;
        }
      }

      // Cycle gobo slots on the selected lamp: Numpad 7 / Home / [ (prev) and Numpad 9 / PageUp / ] (next)
      if (e.code === "Numpad7" || e.key === "Home" || e.key === "[") {
        e.preventDefault();
        this.cycleSlot(-1);
        return;
      }
      if (e.code === "Numpad9" || e.key === "PageUp" || e.key === "]") {
        e.preventDefault();
        this.cycleSlot(1);
        return;
      }

      // Hold Space for momentary Work Lights inspection
      if (e.code === "Space") {
        e.preventDefault();
        if (!this.workLightsHeld && !this.isTransitioning) {
          this.workLightsHeld = true;
          this.audio.playSfx("blackout");
          this.refreshUI();
        }
        return;
      }

      // Undo (Ctrl+Z / Cmd+Z)
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
        e.preventDefault();
        this.undo();
        return;
      }

      // Lamp selection (top-row digits 1..9 only — leave Numpad free for slot hotkeys!)
      if (e.code.startsWith("Digit")) {
        const idx = parseInt(e.code.replace("Digit", ""), 10) - 1;
        if (idx >= 0 && idx < this.level.lamps.length) {
          this.selectLamp(idx);
        }
        return;
      }

      if (e.key === "ArrowLeft") {
        e.preventDefault();
        this.stepLamp(this.selectedLamp, -1, 0);
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        this.stepLamp(this.selectedLamp, 1, 0);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        this.stepLamp(this.selectedLamp, 0, -1);
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        this.stepLamp(this.selectedLamp, 0, 1);
      } else if (e.key.toLowerCase() === "o") {
        this.toggleLamp(this.selectedLamp);
      } else if (["r", "h", "f", "v"].includes(e.key.toLowerCase())) {
        const slots = this.lampStates[this.selectedLamp].slots;
        let si = this.selectedSlot;
        if (!slots[si]) {
          si = slots.findIndex((s) => s !== null);
        }
        if (si >= 0) {
          const k = e.key.toLowerCase();
          this.transformGobo(
            this.selectedLamp,
            si,
            k === "r" ? "rot" : k === "v" ? "flipV" : "flipH"
          );
        }
      } else if (e.key === "Backspace" || e.key === "Delete") {
        const slots = this.lampStates[this.selectedLamp].slots;
        let si = this.selectedSlot;
        if (!slots[si]) si = slots.findIndex((s) => s !== null);
        if (si >= 0) this.removeGobo(this.selectedLamp, si);
      }
    });

    window.addEventListener("keyup", (e) => {
      if (e.code === "Space" && this.workLightsHeld) {
        e.preventDefault();
        this.workLightsHeld = false;
        this.audio.playSfx("blackout");
        this.refreshUI();
      }
    });
  }

  _bindAudioUnlock() {
    const unlock = () => {
      this.audio.unlock();
      window.removeEventListener("pointerdown", unlock);
      window.removeEventListener("touchend", unlock);
      window.removeEventListener("keydown", unlock);
    };
    window.addEventListener("pointerdown", unlock);
    window.addEventListener("touchend", unlock);
    window.addEventListener("keydown", unlock);
  }

  _loop(now) {
    const dt = Math.min(0.05, Math.max(0.001, (now - this.lastTime) / 1000));
    this.lastTime = now;
    this.elapsed += dt;

    this.renderer.render(dt, {
      level: this.level,
      lampStates: this.lampStates,
      evaluation: this.evaluation,
      selectedLamp: this.selectedLamp,
      workLights: this.workLights,
      solved: this.solved,
      time: this.elapsed,
    });

    requestAnimationFrame((t) => this._loop(t));
  }
}

window.addEventListener("DOMContentLoaded", () => {
  window.__goboApp = new GoboAndGelApp();
});
