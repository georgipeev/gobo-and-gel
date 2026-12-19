/**
 * Lighting Booth Console UI (Single-Act Playbill, Dimmer channels, Gobo Slots,
 * Subtractive Gel Slots, Gobo Case & Gel Folio).
 * - Full iPad / tablet touch support:
 *   * Thumb-friendly Hold-to-Peek Target button (momentary Spacebar equivalent)
 *   * True pointer-based touch drag-and-drop with floating ghost (since HTML5 DnD
 *     doesn't work on iPadOS Safari) + 1-tap pick & 2nd-tap quick-slot
 *   * Generous touch tap targets and zero-overflow fixed-width slots
 */

import {
  COLOR_NAMES,
  LIGHT_HEX,
  DEPTH_LABELS,
  DEPTH_SHORT,
  transformPattern,
} from "./engine.js";

const CHANNEL_PIPS = {
  1: "R",
  2: "G",
  3: "R·G",
  4: "B",
  5: "R·B",
  6: "G·B",
  7: "R·G·B",
};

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

/** Build glowing translucent theater gel slide preview. */
function buildGelSwatchHtml(colorMask, small = false) {
  const hex = LIGHT_HEX[colorMask] || "#ffffff";
  const pips = CHANNEL_PIPS[colorMask] || "";
  return `<div class="gel-swatch${small ? " small" : ""}" style="--gel-color:${hex}">
    <span class="gel-pips">${pips}</span>
  </div>`;
}

export class BoothUI {
  constructor(callbacks) {
    this.cb = callbacks;
    this.pickedGoboId = null;
    this.pickedGelId = null;
    this.touchDrag = null;
    this.suppressNextClick = false;

    this.els = {
      boothShell: document.querySelector(".booth-shell"),
      consoleEl: document.querySelector(".console"),
      prevCueBtn: document.getElementById("prevCueBtn"),
      nextNavBtn: document.getElementById("nextNavBtn"),
      currentCueBadge: document.getElementById("currentCueBadge"),
      playTitle: document.getElementById("playTitle"),
      sceneSubtitle: document.getElementById("sceneSubtitle"),
      briefingText: document.getElementById("briefingText"),
      movesVal: document.getElementById("movesVal"),
      parVal: document.getElementById("parVal"),
      workLightsBtn: document.getElementById("workLightsBtn"),
      peekTargetBtn: document.getElementById("peekTargetBtn"),
      undoBtn: document.getElementById("undoBtn"),
      resetBtn: document.getElementById("resetBtn"),
      muteBtn: document.getElementById("muteBtn"),
      helpBtn: document.getElementById("helpBtn"),
      helpModal: document.getElementById("helpModal"),
      closeHelpBtn: document.getElementById("closeHelpBtn"),
      dimmerRack: document.getElementById("dimmerRack"),
      goboTray: document.getElementById("goboTray"),
      gelPanel: document.getElementById("gelPanel"),
      gelTray: document.getElementById("gelTray"),
      curtainOverlay: document.getElementById("curtainOverlay"),
      curtainTitle: document.getElementById("curtainTitle"),
      curtainStats: document.getElementById("curtainStats"),
      nextCueBtn: document.getElementById("nextCueBtn"),
      replayCueBtn: document.getElementById("replayCueBtn"),
    };

    this._bindStaticButtons();
    this._bindGlobalTouchDrag();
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

    // Thumb-friendly Hold-to-Peek Target button (momentary Spacebar equivalent!)
    const peekBtn = this.els.peekTargetBtn;
    if (peekBtn) {
      const releasePeek = () => this.cb.onSetPeekTarget(false);
      peekBtn.addEventListener("pointerdown", (e) => {
        e.preventDefault();
        try {
          peekBtn.setPointerCapture(e.pointerId);
        } catch {}
        this.cb.onSetPeekTarget(true);
      });
      peekBtn.addEventListener("pointerup", releasePeek);
      peekBtn.addEventListener("pointercancel", releasePeek);
      peekBtn.addEventListener("lostpointercapture", releasePeek);
      peekBtn.addEventListener("contextmenu", (e) => e.preventDefault());
    }
  }

  /** Pointer-based drag-and-drop for touch & pen devices (iPadOS Safari compatible!). */
  _bindGlobalTouchDrag() {
    window.addEventListener(
      "pointermove",
      (e) => {
        const td = this.touchDrag;
        if (!td || e.pointerId !== td.pointerId) return;
        const dist = Math.hypot(e.clientX - td.startX, e.clientY - td.startY);
        if (!td.active && dist >= 9) {
          td.active = true;
          this.clearPicked();
          const ghost = document.createElement("div");
          ghost.className = "touch-drag-ghost";
          ghost.innerHTML = td.ghostHtml;
          document.body.appendChild(ghost);
          td.ghostEl = ghost;
        }
        if (!td.active) return;
        e.preventDefault();
        td.ghostEl.style.transform = `translate(${e.clientX}px, ${e.clientY}px)`;

        // Highlight hovered compatible drop slot
        const targetClass = td.kind === "gobo" ? ".gobo-slot" : ".gel-slot";
        const hits = document.elementsFromPoint(e.clientX, e.clientY);
        const slot = hits.find((el) => el.matches && el.matches(targetClass)) || null;
        if (td.hoveredSlot !== slot) {
          if (td.hoveredSlot) td.hoveredSlot.classList.remove("drag-over");
          if (slot) slot.classList.add("drag-over");
          td.hoveredSlot = slot;
        }
      },
      { passive: false }
    );

    const finishTouchDrag = (e) => {
      const td = this.touchDrag;
      if (!td || e.pointerId !== td.pointerId) return;
      const wasActive = td.active;
      const hovered = td.hoveredSlot;
      if (hovered) hovered.classList.remove("drag-over");
      if (td.ghostEl) td.ghostEl.remove();
      this.touchDrag = null;

      if (!wasActive) return;
      this.suppressNextClick = true;
      setTimeout(() => {
        this.suppressNextClick = false;
      }, 120);

      const p = td.payload;
      if (hovered) {
        const li = parseInt(hovered.dataset.lampIndex, 10);
        if (td.kind === "gobo") {
          const si = parseInt(hovered.dataset.slotIndex, 10);
          if (p.type === "tray-gobo") {
            this.cb.onPlaceGobo(p.goboId, li, si);
          } else if (p.type === "slot-gobo") {
            this.cb.onMoveSlotGobo(p.lampIndex, p.slotIndex, li, si);
          }
        } else {
          const gi = parseInt(hovered.dataset.gelIndex, 10);
          if (p.type === "tray-gel") {
            this.cb.onPlaceGel(p.gelId, li, gi);
          } else if (p.type === "slot-gel") {
            this.cb.onMoveSlotGel(p.lampIndex, p.gelSlotIndex, li, gi);
          }
        }
      } else {
        // Dragging an already-slotted gobo/gel off its slot removes it cleanly
        if (p.type === "slot-gobo") {
          this.cb.onRemoveGobo(p.lampIndex, p.slotIndex);
        } else if (p.type === "slot-gel") {
          this.cb.onRemoveGel(p.lampIndex, p.gelSlotIndex);
        }
      }
    };

    window.addEventListener("pointerup", finishTouchDrag);
    window.addEventListener("pointercancel", finishTouchDrag);
  }

  _attachTouchDrag(el, kind, payload, ghostHtml) {
    el.addEventListener("pointerdown", (e) => {
      if (e.pointerType !== "touch" && e.pointerType !== "pen") return;
      if (e.target.closest("button")) return;
      this.touchDrag = {
        pointerId: e.pointerId,
        startX: e.clientX,
        startY: e.clientY,
        active: false,
        kind,
        payload,
        ghostHtml,
        ghostEl: null,
        hoveredSlot: null,
      };
    });
    el.addEventListener("contextmenu", (e) => e.preventDefault());
  }

  clearPicked() {
    this.pickedGoboId = null;
    this.pickedGelId = null;
  }

  clearPickedGobo() {
    this.clearPicked();
  }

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

  renderHeader(level, moves, workLights, canUndo, muted, solved = false) {
    this.els.playTitle.textContent = `Cue ${level.cueNumber} · ${level.playTitle}`;
    this.els.sceneSubtitle.textContent = `${level.sceneTitle} — ${level.subtitle}`;
    this.els.briefingText.textContent = level.briefing;
    this.els.movesVal.textContent = String(moves);
    this.els.parVal.textContent = String(level.parMoves);
    this.els.workLightsBtn.classList.toggle("active", workLights);
    this.els.workLightsBtn.setAttribute("aria-pressed", String(workLights));
    if (this.els.peekTargetBtn) {
      this.els.peekTargetBtn.classList.toggle("active", workLights);
      this.els.peekTargetBtn.classList.toggle("hidden", solved);
    }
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
    const gelMap = {};
    for (const g of level.gels || []) gelMap[g.id] = g;

    const placedGoboLoc = {};
    const placedGelLoc = {};
    lampStates.forEach((st, li) => {
      st.slots.forEach((sl, si) => {
        if (sl) placedGoboLoc[sl.goboId] = { lampIndex: li, slotIndex: si };
      });
      (st.gels || []).forEach((gid, gi) => {
        if (gid) placedGelLoc[gid] = { lampIndex: li, gelSlotIndex: gi };
      });
    });

    // Mark dense multi-lamp cues (e.g. Cue 12: 3 lamps with stacked gobos + stacked gels)
    // so all 3 lamps fit cleanly on ONE row and Gobo Case + Gel Folio sit side-by-side beneath
    const totalLampSlots = level.lamps.reduce(
      (sum, l) => sum + (l.goboSlots || 0) + (l.gelSlots || 0),
      0
    );
    const isDenseCue = level.lamps.length >= 3 && totalLampSlots >= 10;
    if (this.els.boothShell) {
      this.els.boothShell.classList.toggle("dense-cue", isDenseCue);
    }

    // 1. Render Dimmer & Spotlight Channels
    this.els.dimmerRack.innerHTML = "";
    level.lamps.forEach((lamp, li) => {
      const st = lampStates[li];
      const proj = evaluation.lampProjections[li];
      const colHex = proj.color > 0 ? LIGHT_HEX[proj.color] : "#ef4444";
      const stop = lamp.stops[st.stopIndex];
      const isSelected = li === selectedLamp;
      const gelSlotCount = lamp.gelSlots || 0;
      const isBlocked = st.on && proj.color === 0;

      const card = document.createElement("div");
      card.className = `lamp-channel${isSelected ? " selected" : ""}${!st.on ? " is-off" : ""}${
        isBlocked ? " is-blocked" : ""
      }`;
      card.style.setProperty("--lamp-color", colHex);

      card.addEventListener("click", (e) => {
        if (this.suppressNextClick || e.target.closest("button")) return;
        this.cb.onSelectLamp(li);
      });

      const baseHex = LIGHT_HEX[lamp.baseColor] || "#ffffff";
      const colorFlowHtml =
        gelSlotCount > 0
          ? `<span class="color-flow" title="Bulb ${COLOR_NAMES[lamp.baseColor]} filtered to ${
              proj.color > 0 ? COLOR_NAMES[proj.color] : "Blocked"
            }"><i class="dot" style="background:${baseHex}"></i>→${
              proj.color > 0
                ? `<i class="dot" style="background:${colHex}"></i><span>${COLOR_NAMES[proj.color]}</span>`
                : `<span class="blocked-txt">Blocked</span>`
            }</span>`
          : "";

      const head = document.createElement("div");
      head.className = "lamp-head";
      head.innerHTML = `
        <div class="lamp-id-wrap">
          <span class="lamp-num" style="border-color:${colHex}">${li + 1}</span>
          <div class="lamp-meta">
            <span class="lamp-name">${lamp.name}</span>
            <span class="lamp-stop-tag">${stop.label || DEPTH_LABELS[stop.depth]} · ${DEPTH_SHORT[stop.depth]} ${colorFlowHtml}</span>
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

      // Rail step buttons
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

      // Gobo slots
      const slotsWrap = document.createElement("div");
      slotsWrap.className = "gobo-slots";

      for (let si = 0; si < lamp.goboSlots; si++) {
        const placed = st.slots[si];
        const slotEl = document.createElement("div");
        const isActiveSlot = isSelected && selectedSlot === si;
        const canDropClick = !!this.pickedGoboId;
        slotEl.dataset.lampIndex = String(li);
        slotEl.dataset.slotIndex = String(si);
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
          if (this.suppressNextClick || e.target.closest(".slot-tools button")) return;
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
          const svgHtml = buildGoboSvg(tpat, proj.color > 0 ? colHex : "#94847a", 38);

          const preview = document.createElement("div");
          preview.className = "slot-preview";
          preview.draggable = true;
          preview.title = `${gobo.name} (Slot ${si + 1}) — Drag to move or use R/H/V`;
          preview.innerHTML = svgHtml;
          preview.addEventListener("dragstart", (e) => {
            e.dataTransfer.setData(
              "application/json",
              JSON.stringify({ type: "slot-gobo", lampIndex: li, slotIndex: si })
            );
          });
          this._attachTouchDrag(
            preview,
            "gobo",
            { type: "slot-gobo", lampIndex: li, slotIndex: si },
            buildGoboSvg(tpat, proj.color > 0 ? colHex : "#f2ca78", 52)
          );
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
          slotEl.innerHTML = `<span class="slot-empty-label">Slot ${si + 1}<br/><small>${
            canDropClick ? "Tap here" : "Open"
          }</small></span>`;
        }

        slotsWrap.appendChild(slotEl);
      }

      body.appendChild(slotsWrap);

      // Subtractive Gel Slots (Act II)
      if (gelSlotCount > 0) {
        const gelWrap = document.createElement("div");
        gelWrap.className = "gel-slots";

        for (let gi = 0; gi < gelSlotCount; gi++) {
          const gelId = (st.gels || [])[gi] || null;
          const gel = gelId ? gelMap[gelId] : null;
          const gelSlot = document.createElement("div");
          const canDropGel = !!this.pickedGelId;
          gelSlot.dataset.lampIndex = String(li);
          gelSlot.dataset.gelIndex = String(gi);
          gelSlot.className = `gel-slot${gel ? " filled" : " empty"}${canDropGel ? " drop-ready" : ""}`;

          gelSlot.addEventListener("dragover", (e) => {
            e.preventDefault();
            gelSlot.classList.add("drag-over");
          });
          gelSlot.addEventListener("dragleave", () => gelSlot.classList.remove("drag-over"));
          gelSlot.addEventListener("drop", (e) => {
            e.preventDefault();
            gelSlot.classList.remove("drag-over");
            const raw = e.dataTransfer.getData("application/json");
            if (!raw) return;
            try {
              const payload = JSON.parse(raw);
              if (payload.type === "tray-gel") {
                this.cb.onPlaceGel(payload.gelId, li, gi);
              } else if (payload.type === "slot-gel") {
                this.cb.onMoveSlotGel(payload.lampIndex, payload.gelSlotIndex, li, gi);
              }
            } catch {}
          });

          gelSlot.addEventListener("click", (e) => {
            if (this.suppressNextClick || e.target.closest("button")) return;
            e.stopPropagation();
            if (this.pickedGelId) {
              const id = this.pickedGelId;
              this.pickedGelId = null;
              this.cb.onPlaceGel(id, li, gi);
            } else {
              this.cb.onSelectLamp(li);
            }
          });

          if (gel) {
            const dragWrap = document.createElement("div");
            dragWrap.className = "gel-slot-inner";
            dragWrap.draggable = true;
            dragWrap.title = `${gel.name} (${COLOR_NAMES[gel.color]} · ${CHANNEL_PIPS[gel.color]}) — Drag to move`;
            dragWrap.innerHTML = `${buildGelSwatchHtml(gel.color, true)}<span class="gel-slot-name">${COLOR_NAMES[gel.color]}</span>`;
            dragWrap.addEventListener("dragstart", (e) => {
              e.dataTransfer.setData(
                "application/json",
                JSON.stringify({ type: "slot-gel", lampIndex: li, gelSlotIndex: gi })
              );
            });
            this._attachTouchDrag(
              dragWrap,
              "gel",
              { type: "slot-gel", lampIndex: li, gelSlotIndex: gi },
              buildGelSwatchHtml(gel.color, false)
            );
            gelSlot.appendChild(dragWrap);

            const rmBtn = document.createElement("button");
            rmBtn.type = "button";
            rmBtn.className = "tool-btn danger gel-rm";
            rmBtn.title = "Remove Gel";
            rmBtn.textContent = "×";
            rmBtn.addEventListener("click", (e) => {
              e.stopPropagation();
              this.cb.onRemoveGel(li, gi);
            });
            gelSlot.appendChild(rmBtn);
          } else {
            gelSlot.innerHTML = `<span class="slot-empty-label">Gel ${gi + 1}<br/><small>${
              canDropGel ? "Tap" : "Clear"
            }</small></span>`;
          }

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
      const loc = placedGoboLoc[gobo.id];
      const isPicked = this.pickedGoboId === gobo.id;
      const card = document.createElement("div");
      card.className = `tray-card${loc ? " in-use" : ""}${isPicked ? " picked" : ""}`;
      card.draggable = true;
      card.title = loc
        ? `${gobo.name} — Currently in Lamp ${loc.lampIndex + 1} (tap to focus, or drag to reassign)`
        : `${gobo.name} — Drag onto a lamp slot, or tap to pick & tap again to slot`;

      const badgeText = loc ? `Lamp ${loc.lampIndex + 1}` : `${gobo.size}×${gobo.size}`;
      const locColor = loc ? evaluation.lampProjections[loc.lampIndex].color : 0;
      const tint = loc ? (locColor > 0 ? LIGHT_HEX[locColor] : "#94847a") : "#f2ca78";

      card.innerHTML = `
        ${buildGoboSvg(gobo.pattern, tint, 42)}
        <span class="tray-name">${gobo.name}</span>
        <span class="tray-meta">${badgeText}</span>
      `;

      card.addEventListener("dragstart", (e) => {
        this.clearPicked();
        e.dataTransfer.setData(
          "application/json",
          JSON.stringify({ type: "tray-gobo", goboId: gobo.id })
        );
      });
      this._attachTouchDrag(
        card,
        "gobo",
        { type: "tray-gobo", goboId: gobo.id },
        buildGoboSvg(gobo.pattern, "#f2ca78", 52)
      );

      card.addEventListener("click", () => {
        if (this.suppressNextClick) return;
        if (this.pickedGoboId === gobo.id) {
          // 2nd tap on already-picked gobo -> quick-slot into selected lamp (iPad-friendly!)
          this.clearPicked();
          this.cb.onQuickSlotGobo(gobo.id);
          return;
        }
        if (loc && !this.pickedGoboId) {
          this.cb.onSelectSlot(loc.lampIndex, loc.slotIndex);
          return;
        }
        this.pickedGelId = null;
        this.pickedGoboId = gobo.id;
        this.cb.onUiRefresh();
      });

      card.addEventListener("dblclick", () => {
        this.clearPicked();
        this.cb.onQuickSlotGobo(gobo.id);
      });

      this.els.goboTray.appendChild(card);
    });

    // 3. Render Gel Folio (shown automatically on Act II cues with gels)
    const gels = level.gels || [];
    if (gels.length === 0) {
      this.els.gelPanel.classList.add("hidden");
      this.els.gelTray.innerHTML = "";
    } else {
      this.els.gelPanel.classList.remove("hidden");
      this.els.gelTray.innerHTML = "";
      gels.forEach((gel) => {
        const loc = placedGelLoc[gel.id];
        const isPicked = this.pickedGelId === gel.id;
        const card = document.createElement("div");
        card.className = `tray-card gel-card${loc ? " in-use" : ""}${isPicked ? " picked" : ""}`;
        card.draggable = true;
        card.title = loc
          ? `${gel.name} (${COLOR_NAMES[gel.color]} · ${CHANNEL_PIPS[gel.color]}) — In Lamp ${loc.lampIndex + 1}`
          : `${gel.name} (${COLOR_NAMES[gel.color]} · ${CHANNEL_PIPS[gel.color]}) — Drag onto a gel slot, or tap twice to quick-slot`;

        const badgeText = loc ? `Lamp ${loc.lampIndex + 1}` : COLOR_NAMES[gel.color];
        card.innerHTML = `
          ${buildGelSwatchHtml(gel.color, false)}
          <span class="tray-name">${gel.name}</span>
          <span class="tray-meta">${badgeText}</span>
        `;

        card.addEventListener("dragstart", (e) => {
          this.clearPicked();
          e.dataTransfer.setData(
            "application/json",
            JSON.stringify({ type: "tray-gel", gelId: gel.id })
          );
        });
        this._attachTouchDrag(
          card,
          "gel",
          { type: "tray-gel", gelId: gel.id },
          buildGelSwatchHtml(gel.color, false)
        );

        card.addEventListener("click", () => {
          if (this.suppressNextClick) return;
          if (this.pickedGelId === gel.id) {
            this.clearPicked();
            this.cb.onQuickSlotGel(gel.id);
            return;
          }
          if (loc && !this.pickedGelId) {
            this.cb.onSelectLamp(loc.lampIndex);
            return;
          }
          this.pickedGoboId = null;
          this.pickedGelId = gel.id;
          this.cb.onUiRefresh();
        });

        card.addEventListener("dblclick", () => {
          this.clearPicked();
          this.cb.onQuickSlotGel(gel.id);
        });

        this.els.gelTray.appendChild(card);
      });
    }
  }
}
