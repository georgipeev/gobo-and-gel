"""FastAPI server for Gobo & Gel (Stony Ln Labs webhub compatible)."""

from __future__ import annotations

import importlib.util
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import uvicorn

BASE_DIR = Path(__file__).resolve().parent


def _load_local_levels():
    spec = importlib.util.spec_from_file_location("gobo_and_gel_levels", BASE_DIR / "levels.py")
    if spec is None or spec.loader is None:
        raise ImportError("Unable to load local levels.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_levels_mod = _load_local_levels()
LEVELS = _levels_mod.LEVELS
get_public_levels = _levels_mod.get_public_levels
project_state = _levels_mod.project_state

STATIC_DIR = BASE_DIR / "static"
PROGRESS_FILE = BASE_DIR / "progress.json"
HIGHSCORES_FILE = BASE_DIR / "highscores.txt"
MAX_HIGH_SCORES = 10

_PROGRESS_LOCK = threading.Lock()
_SCORES_LOCK = threading.Lock()

app = FastAPI(title="Gobo & Gel")


class SolveSubmission(BaseModel):
    level_id: str = Field(..., min_length=1, max_length=64)
    moves: int = Field(..., ge=0, le=100000)
    elapsed_seconds: float = Field(default=0.0, ge=0.0, lt=864000.0)


class HighScoreSubmission(BaseModel):
    name: str = Field(default="Anonymous", max_length=32)
    score: int = Field(..., ge=0, le=1000000)
    total_moves: int = Field(..., ge=0, le=1000000)
    time_seconds: float = Field(default=0.0, ge=0.0, lt=864000.0)


class VerifyRequest(BaseModel):
    level_id: str
    lamp_states: list[dict[str, Any]]


def calculate_cue_score(moves: int, par_moves: int) -> int:
    """Points earned for solving a cue (1000 at Par, +50 per move under Par, -35 over Par, min 250)."""
    if moves <= par_moves:
        return 1000 + (par_moves - moves) * 50
    return max(250, 1000 - (moves - par_moves) * 35)


def _sanitize_name(raw_name: str) -> str:
    cleaned = " ".join(raw_name.replace("|", " ").split()).strip()
    return cleaned[:24] if cleaned else "Anonymous"


def _score_sort_key(entry: dict[str, Any]) -> tuple[int, int, float, str]:
    """Higher score wins; ties broken by fewer total moves, then faster time."""
    return (
        -int(entry["score"]),
        int(entry["total_moves"]),
        float(entry["time_seconds"]),
        str(entry["date"]),
    )


def _read_highscores_unlocked() -> list[dict[str, Any]]:
    if not HIGHSCORES_FILE.is_file():
        return []
    entries: list[dict[str, Any]] = []
    for line in HIGHSCORES_FILE.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        parts = [p.strip() for p in stripped.split("|")]
        if len(parts) < 4:
            continue
        try:
            score_val = int(parts[0])
            moves_val = int(parts[1])
            time_val = round(float(parts[2]), 1)
            if score_val < 0 or moves_val < 0 or time_val < 0:
                continue
            name_val = _sanitize_name(parts[3])
            date_val = parts[4] if len(parts) >= 5 else ""
            entries.append(
                {
                    "score": score_val,
                    "total_moves": moves_val,
                    "time_seconds": time_val,
                    "name": name_val,
                    "date": date_val,
                }
            )
        except ValueError:
            continue
    entries.sort(key=_score_sort_key)
    return entries[:MAX_HIGH_SCORES]


def _write_highscores_unlocked(entries: list[dict[str, Any]]) -> None:
    lines = [
        "# Gobo & Gel - Global High Scores",
        "# Format: score | total_moves | time_seconds | name | recorded_at",
    ]
    for e in entries[:MAX_HIGH_SCORES]:
        lines.append(
            f"{int(e['score'])} | {int(e['total_moves'])} | {float(e['time_seconds']):.1f} | {e['name']} | {e['date']}"
        )
    HIGHSCORES_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _qualifies(candidate: dict[str, Any], existing: list[dict[str, Any]]) -> bool:
    if len(existing) < MAX_HIGH_SCORES:
        return True
    return _score_sort_key(candidate) < _score_sort_key(existing[-1])


def _read_progress_unlocked() -> dict[str, Any]:
    if not PROGRESS_FILE.is_file():
        return {"solved": {}, "finale_recorded": False}
    try:
        data = json.loads(PROGRESS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("solved"), dict):
            data.setdefault("finale_recorded", False)
            return data
    except Exception:
        pass
    return {"solved": {}, "finale_recorded": False}


def _write_progress_unlocked(data: dict[str, Any]) -> None:
    PROGRESS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _compute_run_totals(data: dict[str, Any]) -> dict[str, Any]:
    solved = data.get("solved", {})
    total_score = 0
    total_moves = 0
    total_par = 0
    total_time = 0.0
    for lv in LEVELS:
        par = int(lv["parMoves"])
        total_par += par
        rec = solved.get(lv["id"])
        if isinstance(rec, dict):
            m = int(rec.get("best_moves", par))
            s = int(rec.get("best_score", calculate_cue_score(m, par)))
            t = float(rec.get("best_seconds", 0.0))
            total_moves += m
            total_score += s
            total_time += t
    return {
        "total_score": total_score,
        "total_moves": total_moves,
        "total_par": total_par,
        "time_seconds": round(total_time, 1),
    }


@app.middleware("http")
async def disable_code_cache(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.endswith((".html", ".js", ".css")):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/levels")
def api_levels() -> JSONResponse:
    return JSONResponse({"levels": get_public_levels()}, headers={"Cache-Control": "no-store"})


@app.get("/api/progress")
def api_get_progress() -> JSONResponse:
    with _PROGRESS_LOCK:
        return JSONResponse(_read_progress_unlocked(), headers={"Cache-Control": "no-store"})


@app.post("/api/progress")
def api_record_progress(payload: SolveSubmission) -> JSONResponse:
    level = next((lv for lv in LEVELS if lv["id"] == payload.level_id), None)
    if level is None:
        raise HTTPException(status_code=404, detail="Unknown cue ID")

    cue_score = calculate_cue_score(payload.moves, int(level["parMoves"]))
    is_last_cue = payload.level_id == LEVELS[-1]["id"]

    with _PROGRESS_LOCK:
        data = _read_progress_unlocked()
        prev = data["solved"].get(payload.level_id)
        best_moves = payload.moves
        best_score = cue_score
        best_seconds = round(float(payload.elapsed_seconds), 1)

        if isinstance(prev, dict):
            if isinstance(prev.get("best_moves"), int):
                best_moves = min(prev["best_moves"], payload.moves)
            if isinstance(prev.get("best_score"), int):
                best_score = max(prev["best_score"], cue_score)
            else:
                best_score = max(calculate_cue_score(best_moves, int(level["parMoves"])), cue_score)
            if isinstance(prev.get("best_seconds"), (int, float)) and prev["best_seconds"] > 0:
                best_seconds = min(float(prev["best_seconds"]), best_seconds) if best_seconds > 0 else float(prev["best_seconds"])

        data["solved"][payload.level_id] = {
            "best_moves": best_moves,
            "best_score": best_score,
            "best_seconds": round(best_seconds, 1),
            "last_solved": datetime.now(timezone.utc).isoformat(),
        }

        first_finale = bool(is_last_cue and not data.get("finale_recorded", False))
        finale_summary: dict[str, Any] | None = None
        if first_finale:
            data["finale_recorded"] = True
            totals = _compute_run_totals(data)
            candidate = {
                "score": totals["total_score"],
                "total_moves": totals["total_moves"],
                "time_seconds": totals["time_seconds"],
                "date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
            with _SCORES_LOCK:
                existing = _read_highscores_unlocked()
                qualifies = _qualifies(candidate, existing)
            finale_summary = {
                **totals,
                "qualifies": qualifies,
                "scores": existing,
            }

        _write_progress_unlocked(data)
        resp = {
            **data,
            "cue_score": cue_score,
            "first_finale": first_finale,
            "finale_summary": finale_summary,
        }
        return JSONResponse(resp, headers={"Cache-Control": "no-store"})


@app.get("/api/highscores")
def api_get_highscores() -> JSONResponse:
    with _SCORES_LOCK:
        scores = _read_highscores_unlocked()
    return JSONResponse(
        {"max_entries": MAX_HIGH_SCORES, "scores": scores},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/highscores")
def api_post_highscores(submission: HighScoreSubmission) -> JSONResponse:
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    entry = {
        "name": _sanitize_name(submission.name),
        "score": int(submission.score),
        "total_moves": int(submission.total_moves),
        "time_seconds": round(float(submission.time_seconds), 1),
        "date": now_iso,
    }
    with _SCORES_LOCK:
        scores = _read_highscores_unlocked()
        if not _qualifies(entry, scores):
            return JSONResponse(
                {
                    "saved": False,
                    "qualifies": False,
                    "rank": None,
                    "max_entries": MAX_HIGH_SCORES,
                    "scores": scores,
                },
                headers={"Cache-Control": "no-store"},
            )
        scores.append(entry)
        scores.sort(key=_score_sort_key)
        scores = scores[:MAX_HIGH_SCORES]
        _write_highscores_unlocked(scores)
        rank = next((i + 1 for i, item in enumerate(scores) if item is entry), None)

    return JSONResponse(
        {
            "saved": True,
            "qualifies": True,
            "rank": rank,
            "max_entries": MAX_HIGH_SCORES,
            "scores": scores,
        },
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/verify")
def api_verify(payload: VerifyRequest) -> JSONResponse:
    level = next((lv for lv in LEVELS if lv["id"] == payload.level_id), None)
    if level is None:
        raise HTTPException(status_code=404, detail="Unknown cue ID")
    projected = project_state(level, payload.lamp_states)
    return JSONResponse({"solved": projected == level["target"]})


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


if __name__ == "__main__":
    uvicorn.run("server:app", host="127.0.0.1", port=8091, reload=False)
