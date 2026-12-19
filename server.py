"""FastAPI server for Gobo & Gel (Stony Ln Labs webhub compatible)."""

from __future__ import annotations

import importlib.util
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
HIGHSCORES_FILE = BASE_DIR / "highscores.txt"
MAX_HIGH_SCORES = 10

_SCORES_LOCK = threading.Lock()

app = FastAPI(title="Gobo & Gel")


class HighScoreSubmission(BaseModel):
    name: str = Field(default="Anonymous", max_length=32)
    score: int = Field(..., ge=0, le=1000000)
    total_moves: int = Field(..., ge=0, le=1000000)
    time_seconds: float = Field(default=0.0, ge=0.0, lt=864000.0)


class VerifyRequest(BaseModel):
    level_id: str
    lamp_states: list[dict[str, Any]]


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
