# Gobo & Gel

A 2.5D theater lighting puzzle game built for **Stony Ln Labs (`webhub`)**.

Step into the lighting booth of a grand theater and complete the painted cyclorama backdrop for six iconic plays by sliding spotlights along pre-set battens, adjusting depth zoom (`0.5×` / `1×` / `2×`), stacking cutout **gobos**, and blending additive RGB beams.

## Act I Playbill
1. ***Romeo & Juliet*** — *Verona Balcony*
2. ***A Midsummer Night's Dream*** — *Enchanted Wood*
3. ***Hamlet*** — *Elsinore Ramparts*
4. ***The Tempest*** — *Prospero's Island*
5. ***Macbeth*** — *The Blasted Heath*
6. ***The Phantom of the Opera*** — *Paris Opera House*

## Controls
- **Select spotlight:** Click a lamp/channel or press `1`–`3`
- **Move along batten / depth rail:** Drag spotlight, click a brass stop, or use `←` `→` `↑` `↓`
- **Place gobos:** Drag from the Gobo Case into a slot, click-to-place, or double-click
- **Cycle gobo slots:** `Numpad 7` / `Home` / `[` and `Numpad 9` / `PageUp` / `]`
- **Rotate / Flip / Remove gobo:** `R` (rotate 90° CW), `H` or `F` (flip horizontal), `V` (flip vertical), `Delete` / `Backspace`
- **Toggle lamp power:** Click dimmer switch or press `O`
- **Work Lights (inspect target):** Click **Work Lights** or hold `Space`
- **Undo:** `Ctrl+Z`
- **Curtain Up! menu:** Arrow keys to choose **Replay Cue** / **Next Cue →**, `Enter` to confirm

## Running

### Via Stony Ln Labs `webhub`
Place this folder alongside `webhub` and run `python hub.py` — **Gobo & Gel** is auto-discovered from `webapp.json` and mounted at `/gobo-and-gel/`.

### Standalone
```bash
pip install -r requirements.txt
python server.py
# Open http://127.0.0.1:8091/
```

## Verification & Audio Generation
- Verify all level solutions and anti-shortcut invariants:
  ```bash
  python levels.py
  ```
- Regenerate the 6 stereo play soundtracks and theater SFX (requires `numpy`):
  ```bash
  python generate_audio.py
  ```
