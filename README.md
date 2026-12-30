# Gobo & Gel

A 2.5D theater lighting puzzle game built for **Stony Ln Labs (`webhub`)**.

Step into the lighting booth of a grand theater and complete the painted cyclorama backdrop for six iconic plays by sliding spotlights along pre-set battens, adjusting depth zoom (`0.5×` / `1×` / `2×`), stacking cutout **gobos**, and blending additive RGB beams.

## Act I Playbill — Gobos, Stacking & Depth Zoom
1. ***Romeo & Juliet*** — *Verona Balcony*
2. ***A Midsummer Night's Dream*** — *Enchanted Wood*
3. ***Hamlet*** — *Elsinore Ramparts*
4. ***The Tempest*** — *Prospero's Island*
5. ***Macbeth*** — *The Blasted Heath*
6. ***The Phantom of the Opera*** — *Paris Opera House*

## Act II Playbill — Subtractive Gels & Combination Gantries
7. ***The Wizard of Oz*** — *Emerald City* (single-gel filtering)
8. ***Cyrano de Bergerac*** — *Parisian Courtyard* (secondary lamp channel filtering)
9. ***The Nutcracker*** — *Land of Sweets* (2-slot CMY multi-gel stacking)
10. ***Faust*** — *The Alchemist's Study* (multi-gel + 2-slot gobo stacking)
11. ***Swan Lake*** — *Moonlit Lake* (full 2D combination gantry rails + gels)
12. ***Othello*** — *Venetian Grand Canal* (grand finale — 3 White lamps, 6 CMY gels, stacked gobos & 3 combination gantries)

## Controls & Modes
- **Game Modes:**
  - **Standard Mode (default):** Per-session linear progression from Cue 1 to Cue 12; finishing Cue 12 records your total score to the server's Global High Scores (`highscores.txt`) if it makes the Top 10.
  - **Explore Mode:** Unlocks the Playbill dropdown and `‹` / `›` arrows to jump to any of the 12 cues freely (no High Scores; switching back to Standard resets progress to Cue 1).
- **Select spotlight:** Click a lamp/channel or press `1`–`3`
- **Move along batten / depth rail:** Drag spotlight, click a brass stop, or use `←` `→` `↑` `↓`
- **Place gobos & gels:** Drag into slots (desktop & iPad touch), tap-to-pick, or double-click/2-tap
- **Cycle gobo slots:** `Numpad 7` / `Home` / `[` and `Numpad 9` / `PageUp` / `]`
- **Rotate / Flip / Remove gobo:** `R` (rotate 90° CW), `H` or `F` (flip horizontal), `V` (flip vertical), `Delete` / `Backspace`
- **Toggle lamp power:** Click dimmer switch or press `O`
- **Work Lights / Peek Target:** Click **Work Lights** to lock, hold **👁 Hold to Peek Target**, or hold `Space`
- **Audio Mute:** Click **Audio** or press `M`
- **Undo:** `Ctrl+Z`

## Running

### Via Stony Ln Labs `webhub`
Place this folder alongside `webhub` and run `python hub.py` — **Gobo & Gel** is auto-discovered from `webapp.json` and mounted at `/gobo-and-gel/`.

### Standalone
```bash
uv sync
uv run python server.py
# Open http://127.0.0.1:8091/
```

## Verification & Audio Generation
- Verify all level solutions and anti-shortcut invariants:
  ```bash
  uv run python levels.py
  ```
- Regenerate the 6 stereo play soundtracks and theater SFX (requires `numpy`):
  ```bash
  uv run --extra audio python generate_audio.py
  ```
