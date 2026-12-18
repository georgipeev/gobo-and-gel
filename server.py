"""FastAPI server for Gobo & Gel (Stony Ln Labs webhub compatible)."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
import importlib.util
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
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
_PROGRESS_LOCK = threading.Lock()

app = FastAPI(title="Gobo & Gel")


class SolveSubmission(BaseModel):
    level_id: str = Field(..., min_length=1, max_length=64)
    moves: int = Field(..., ge=0, le=100000)


class VerifyRequest(BaseModel):
    level_id: str
    lamp_states: list[dict[str, Any]]


def _read_progress_unlocked() -> dict[str, Any]:
    if not PROGRESS_FILE.is_file():
        return {"solved": {}}
    try:
        data = json.loads(PROGRESS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("solved"), dict):
            return data
    except Exception:
        pass
    return {"solved": {}}


def _write_progress_unlocked(data: dict[str, Any]) -> None:
    PROGRESS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/levels")
def api_levels() -> JSONResponse:
    return JSONResponse({"levels": get_public_levels()})


@app.get("/api/progress")
def api_get_progress() -> JSONResponse:
    with _PROGRESS_LOCK:
        return JSONResponse(_read_progress_unlocked())


@app.post("/api/progress")
def api_record_progress(payload: SolveSubmission) -> JSONResponse:
    valid_ids = {lv["id"] for lv in LEVELS}
    if payload.level_id not in valid_ids:
        raise HTTPException(status_code=404, detail="Unknown cue ID")

    with _PROGRESS_LOCK:
        data = _read_progress_unlocked()
        prev = data["solved"].get(payload.level_id)
        best_moves = payload.moves
        if isinstance(prev, dict) and isinstance(prev.get("best_moves"), int):
            best_moves = min(prev["best_moves"], payload.moves)
        data["solved"][payload.level_id] = {
            "best_moves": best_moves,
            "last_solved": datetime.now(timezone.utc).isoformat(),
        }
        _write_progress_unlocked(data)
        return JSONResponse(data)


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
