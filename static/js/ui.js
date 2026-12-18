/**
 * Lighting Booth Console UI (Single-Act Playbill, Dimmer channels, Gobo Slots, Gobo Case).
 * - Displays ONLY the current cue in the top Playbill bar (preserving discovery of future plays).
 * - Compact vertical gobo slot layout (SVG preview on top + 4-button action bar beneath)
 *   so 2-slot lamps (and future Gel slots) fit cleanly with zero overflow.
 */

import {
  LIGHT_HEX,
  DEPTH_LABELS,
  DEPTH_SHORT,
  transformPattern,
} from "./engine.js";

/** Build crisp SVG stencil icon for a gobo pattern. */
export function buildGoboSvg(pattern, colorHex = "#f5d796", sizePx = 42) {
  const n = pattern.length;
  const pad = 2;
  const cell = (100 - pad * 2) / n;
  let rects = "";
  for (let r = 0; r < n; r++) {
    for (let c = 0; c < n; c++) {
      if (!pattern[r][c]) continue;
      const x = (pad + c * cell + 1.5).toFixed(1);
      const y = (pad + r * cell + 1.5).toFixed(1);
      const w = (cell - 3).toFixed(1);
      rects += `<rect x="${x}" y="${y}" width="${w}" height="${w}" rx="2.5" fill="${colorHex}"/>`;
    }
  }
  return `<svg class="gobo-svg" viewBox="0 0 100 100" width="${sizePx}" height="${sizePx}" aria-hidden="true">
    <rect x="1" y="1" width="98" height="98" rx="9" fill="#13101a" stroke="rgba(218,175,98,0.45)" stroke-width="2.5"/>
    ${rects}
  </svg>`;
}

export class BoothUI {
  constructor(callbacks) {
    this.cb = callbacks;
    this.pickedGoboId = null;

    this.els = {
      prevCueBtn: document.getElementById("prevCueBtn"),
      nextNavBtn: document.getElementById("nextNavBtn"),
      currentCueBadge: document.getElementById("currentCueBadge"),
      playTitle: document.getElementById("playTitle"),
      sceneSubtitle: document.getElementById("sceneSubtitle"),
      briefingText: document.getElementById("briefingText"),
      movesVal: document.getElementById("movesVal"),
      parVal: document.getElementById("parVal"),
      workLightsBtn: document.getElementById("workLightsBtn"),
      undoBtn: document.getElementById("undoBtn"),
      resetBtn: document.getElementById("resetBtn"),
      muteBtn: document.getElementById("muteBtn"),
      helpBtn: document.getElementById("helpBtn"),
      helpModal: document.getElementById("helpModal"),
      closeHelpBtn: document.getElementById("closeHelpBtn"),
      dimmerRack: document.getElementById("dimmerRack"),
      goboTray: document.getElementById("goboTray"),
      curtainOverlay: document.getElementById("curtainOverlay"),
      curtainTitle: document.getElementById("curtainTitle"),
      curtainStats: document.getElementById("curtainStats"),
      nextCueBtn: document.getElementById("nextCueBtn"),
      replayCueBtn: document.getElementById("replayCueBtn"),
    };

    this._bindStaticButtons();
  }

  _bindStaticButtons() {
    this.els.prevCueBtn.addEventListener("click", () => this.cb.onPrevCue());
    this.els.nextNavBtn.addEventListener("click", () => this.cb.onNextCue());
    this.els.workLightsBtn.addEventListener("click", () => this.cb.onToggleWorkLights());
    this.els.undoBtn.addEventListener("click", () => this.cb.onUndo());
    this.els.resetBtn.addEventListener("click", () => this.cb.onReset());
    this.els.muteBtn.addEventListener("click", () => this.cb.onToggleMute());
    this.els.helpBtn.addEventListener("click", () => this.els.helpModal.classList.remove("hidden"));
    this.els.closeHelpBtn.addEventListener("click", () => this.els.helpModal.classList.add("hidden"));
    this.els.helpModal.addEventListener("click", (e) => {
      if (e.target === this.els.helpModal) this.els.helpModal.classList.add("hidden");
    });
    this.els.nextCueBtn.addEventListener("click", () => this.cb.onNextCue());
    this.els.replayCueBtn.addEventListener("click", () => this.cb.onReset());
  }

  clearPickedGobo() {
    this.pickedGoboId = null;
  }

  /** Display ONLY the current cue (never spoils future undiscovered plays). */
  renderCurrentAct(level, currentIdx, totalCount, isSolved, canPrev, canNext) {
    this.els.prevCueBtn.disabled = !canPrev;
    this.els.nextNavBtn.disabled = !canNext;
    this.els.currentCueBadge.innerHTML = `
      <span class="cue-num">${level.cueNumber}</span>
      <span class="cue-title-only">${level.act || "Act I"} · ${level.playTitle}</span>
      <span class="cue-of">(${currentIdx + 1}/${totalCount})</span>
      ${isSolved ? '<span class="cue-check" title="Cue Solved">★</span>' : ""}
    `;
  }

  renderHeader(level, moves, workLights, canUndo, muted) {
    this.els.playTitle.textContent = `Cue ${level.cueNumber} · ${level.playTitle}`;
    this.els.sceneSubtitle.textContent = `${level.sceneTitle} — ${level.subtitle}`;
    this.els.briefingText.textContent = level.briefing;
    this.els.movesVal.textContent = String(moves);
    this.els.parVal.textContent = String(level.parMoves);
    this.els.workLightsBtn.classList.toggle("active", workLights);
    this.els.workLightsBtn.setAttribute("aria-pressed", String(workLights));
    this.els.undoBtn.disabled = !canUndo;
    this.els.muteBtn.textContent = muted ? "🔇 Muted" : "🔊 Audio";
  }

  renderCurtainBanner(level, moves, isLastCue, visible, selectedChoice = 1) {
    if (!visible || !level) {
      this.els.curtainOverlay.classList.add("hidden");
      return;
    }
    this.els.curtainTitle.textContent = `Curtain Up! — ${level.playTitle}`;
    const parNote = moves <= level.parMoves ? "Master Lighting Engineer ★" : `Par ${level.parMoves} moves`;
    this.els.curtainStats.textContent = `${level.sceneTitle} illuminated in ${moves} move${moves === 1 ? "" : "s"} · ${parNote}`;
    this.els.nextCueBtn.textContent = isLastCue ? "Encore: Cue 1 ↻" : "Next Cue →";
    this.els.replayCueBtn.classList.toggle("kb-selected", selectedChoice === 0);
    this.els.nextCueBtn.classList.toggle("kb-selected", selectedChoice === 1);
    this.els.curtainOverlay.classList.remove("hidden");
  }

  renderConsole(level, lampStates, evaluation, selectedLamp, selectedSlot) {
    const goboMap = {};
    for (const g of level.gobos) goboMap[g.id] = g;

    const placedLocation = {};
    lampStates.forEach((st, li) => {
      st.slots.forEach((sl, si) => {
        if (sl) placedLocation[sl.goboId] = { lampIndex: li, slotIndex: si };
      });
    });

    const hasAnyMultiSlot = level.lamps.some((l) => l.goboSlots >= 2);
    const hasAnyGelSlots = level.lamps.some((l) => (l.gelSlots || 0) > 0);
    this.els.dimmerRack.classList.toggle("multi-slot-rack", hasAnyMultiSlot);
    this.els.dimmerRack.classList.toggle("gel-slot-rack", hasAnyGelSlots);

    // 1. Render Dimmer & Spotlight Channels
    this.els.dimmerRack.innerHTML = "";
    level.lamps.forEach((lamp, li) => {
      const st = lampStates[li];
      const proj = evaluation.lampProjections[li];
      const colHex = LIGHT_HEX[proj.color] || "#888";
      const stop = lamp.stops[st.stopIndex];
      const isSelected = li === selectedLamp;

      const card = document.createElement("div");
      card.className = `lamp-channel${isSelected ? " selected" : ""}${!st.on ? " is-off" : ""}${
        lamp.goboSlots >= 2 ? " has-multi-slots" : ""
      }${(lamp.gelSlots || 0) > 0 ? " has-gels" : ""}`;
      card.style.setProperty("--lamp-color", colHex);

      card.addEventListener("click", (e) => {
        if (e.target.closest("button")) return;
        this.cb.onSelectLamp(li);
      });

      const head = document.createElement("div");
      head.className = "lamp-head";
      head.innerHTML = `
        <div class="lamp-id-wrap">
          <span class="lamp-num" style="border-color:${colHex}">${li + 1}</span>
          <div class="lamp-meta">
            <span class="lamp-name">${lamp.name}</span>
            <span class="lamp-stop-tag">${stop.label || DEPTH_LABELS[stop.depth]} · ${DEPTH_SHORT[stop.depth]}</span>
          </div>
        </div>
      `;

      const swBtn = document.createElement("button");
      swBtn.type = "button";
      swBtn.className = `dimmer-switch${st.on ? " on" : ""}`;
      swBtn.title = `Toggle Lamp ${li + 1} On/Off (O)`;
      swBtn.textContent = st.on ? "ON" : "OFF";
      swBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        this.cb.onToggleLamp(li);
      });
      head.appendChild(swBtn);
      card.appendChild(head);

      const body = document.createElement("div");
      body.className = "lamp-body";

      // Compact rail directional pad
      const nav = document.createElement("div");
      nav.className = "rail-nav";
      const hasHoriz = new Set(lamp.stops.map((s) => s.cx)).size > 1;
      const hasDepth = new Set(lamp.stops.map((s) => s.depth)).size > 1;

      if (hasHoriz) {
        const row = document.createElement("div");
        row.className = "nav-pair";
        const leftBtn = document.createElement("button");
        leftBtn.type = "button";
        leftBtn.className = "nav-btn";
        leftBtn.title = "Slide Left (←)";
        leftBtn.textContent = "◄";
        leftBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          this.cb.onStepLamp(li, -1, 0);
        });
        const rightBtn = document.createElement("button");
        rightBtn.type = "button";
        rightBtn.className = "nav-btn";
        rightBtn.title = "Slide Right (→)";
        rightBtn.textContent = "►";
        rightBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          this.cb.onStepLamp(li, 1, 0);
        });
        row.appendChild(leftBtn);
        row.appendChild(rightBtn);
        nav.appendChild(row);
      }

      if (hasDepth) {
        const row = document.createElement("div");
        row.className = "nav-pair";
        const upBtn = document.createElement("button");
        upBtn.type = "button";
        upBtn.className = "nav-btn depth-btn";
        upBtn.title = "Move Upstage / Zoom Smaller (↑)";
        upBtn.textContent = "▲";
        upBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          this.cb.onStepLamp(li, 0, -1);
        });
        const dnBtn = document.createElement("button");
        dnBtn.type = "button";
        dnBtn.className = "nav-btn depth-btn";
        dnBtn.title = "Move Downstage / Zoom Larger (↓)";
        dnBtn.textContent = "▼";
        dnBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          this.cb.onStepLamp(li, 0, 1);
        });
        row.appendChild(upBtn);
        row.appendChild(dnBtn);
        nav.appendChild(row);
      }
      body.appendChild(nav);

      // Gobo slots (vertical card: SVG on top + 4-icon bar below -> never overflows!)
      const slotsWrap = document.createElement("div");
      slotsWrap.className = "gobo-slots";

      for (let si = 0; si < lamp.goboSlots; si++) {
        const placed = st.slots[si];
        const slotEl = document.createElement("div");
        const isActiveSlot = isSelected && selectedSlot === si;
        const canDropClick = !!this.pickedGoboId;
        slotEl.className = `gobo-slot${placed ? " filled" : " empty"}${isActiveSlot ? " active-slot" : ""}${
          canDropClick ? " drop-ready" : ""
        }`;

        slotEl.addEventListener("dragover", (e) => {
          e.preventDefault();
          slotEl.classList.add("drag-over");
        });
        slotEl.addEventListener("dragleave", () => slotEl.classList.remove("drag-over"));
        slotEl.addEventListener("drop", (e) => {
          e.preventDefault();
          slotEl.classList.remove("drag-over");
          const raw = e.dataTransfer.getData("application/json");
          if (!raw) return;
          try {
            const payload = JSON.parse(raw);
            if (payload.type === "tray-gobo") {
              this.cb.onPlaceGobo(payload.goboId, li, si);
            } else if (payload.type === "slot-gobo") {
              this.cb.onMoveSlotGobo(payload.lampIndex, payload.slotIndex, li, si);
            }
          } catch {}
        });

        slotEl.addEventListener("click", (e) => {
          if (e.target.closest(".slot-tools button")) return;
          e.stopPropagation();
          if (this.pickedGoboId) {
            const gid = this.pickedGoboId;
            this.pickedGoboId = null;
            this.cb.onPlaceGobo(gid, li, si);
          } else {
            this.cb.onSelectSlot(li, si);
          }
        });

        if (placed && goboMap[placed.goboId]) {
          const gobo = goboMap[placed.goboId];
          const tpat = transformPattern(gobo.pattern, placed.rot, placed.flip);

          const preview = document.createElement("div");
          preview.className = "slot-preview";
          preview.draggable = true;
          preview.title = `${gobo.name} (Slot ${si + 1}) — Drag to move or use R/H/V`;
          preview.innerHTML = buildGoboSvg(tpat, colHex, 38);
          preview.addEventListener("dragstart", (e) => {
            e.dataTransfer.setData(
              "application/json",
              JSON.stringify({ type: "slot-gobo", lampIndex: li, slotIndex: si })
            );
          });
          slotEl.appendChild(preview);

          const tools = document.createElement("div");
          tools.className = "slot-tools";
          const actions = [
            { label: "↻", title: "Rotate 90° CW (R)", fn: () => this.cb.onTransformGobo(li, si, "rot") },
            { label: "⇄", title: "Flip Horizontal (H)", fn: () => this.cb.onTransformGobo(li, si, "flipH") },
            { label: "⇅", title: "Flip Vertical (V)", fn: () => this.cb.onTransformGobo(li, si, "flipV") },
            { label: "×", title: "Remove Gobo (Del)", cls: "danger", fn: () => this.cb.onRemoveGobo(li, si) },
          ];
          for (const act of actions) {
            const b = document.createElement("button");
            b.type = "button";
            b.className = `tool-btn${act.cls ? " " + act.cls : ""}`;
            b.title = act.title;
            b.textContent = act.label;
            b.addEventListener("click", (e) => {
              e.stopPropagation();
              act.fn();
            });
            tools.appendChild(b);
          }
          slotEl.appendChild(tools);
        } else {
          slotEl.innerHTML = `<span class="slot-empty-label">Slot ${si + 1}<br/><small>Open</small></span>`;
        }

        slotsWrap.appendChild(slotEl);
      }

      body.appendChild(slotsWrap);

      // Reserved Gel rack container (renders cleanly when Act II levels include gelSlots > 0)
      if ((lamp.gelSlots || 0) > 0) {
        const gelWrap = document.createElement("div");
        gelWrap.className = "gel-slots";
        for (let gi = 0; gi < lamp.gelSlots; gi++) {
          const gelSlot = document.createElement("div");
          gelSlot.className = "gel-slot empty";
          gelSlot.innerHTML = `<span class="slot-empty-label">Gel ${gi + 1}</span>`;
          gelWrap.appendChild(gelSlot);
        }
        body.appendChild(gelWrap);
      }

      card.appendChild(body);
      this.els.dimmerRack.appendChild(card);
    });

    // 2. Render Gobo Case (Tray)
    this.els.goboTray.innerHTML = "";
    level.gobos.forEach((gobo) => {
      const loc = placedLocation[gobo.id];
      const isPicked = this.pickedGoboId === gobo.id;
      const card = document.createElement("div");
      card.className = `tray-card${loc ? " in-use" : ""}${isPicked ? " picked" : ""}`;
      card.draggable = true;
      card.title = loc
        ? `${gobo.name} — Currently in Lamp ${loc.lampIndex + 1} (click to focus, or drag to reassign)`
        : `${gobo.name} — Drag onto a lamp slot, click to pick, or double-click to slot`;

      const badgeText = loc ? `Lamp ${loc.lampIndex + 1}` : `${gobo.size}×${gobo.size}`;
      const tint = loc
        ? LIGHT_HEX[evaluation.lampProjections[loc.lampIndex].color]
        : "#f2ca78";

      card.innerHTML = `
        ${buildGoboSvg(gobo.pattern, tint, 44)}
        <span class="tray-name">${gobo.name}</span>
        <span class="tray-meta">${badgeText}</span>
      `;

      card.addEventListener("dragstart", (e) => {
        this.pickedGoboId = null;
        e.dataTransfer.setData(
          "application/json",
          JSON.stringify({ type: "tray-gobo", goboId: gobo.id })
        );
      });

      card.addEventListener("click", () => {
        if (loc && !this.pickedGoboId) {
          this.cb.onSelectSlot(loc.lampIndex, loc.slotIndex);
          return;
        }
        this.pickedGoboId = this.pickedGoboId === gobo.id ? null : gobo.id;
        this.cb.onUiRefresh();
      });

      card.addEventListener("dblclick", () => {
        this.pickedGoboId = null;
        this.cb.onQuickSlotGobo(gobo.id);
      });

      this.els.goboTray.appendChild(card);
    });
  }
}
