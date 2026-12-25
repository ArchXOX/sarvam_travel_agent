"""Saves complete test runs so versions of the project can be compared later."""
import json
import re
from datetime import datetime
from pathlib import Path

from .checks import score_plan


def save_run(folder: str, case: str, plan: dict | None, seconds: float, stats, error: str = "") -> Path:
    from .config import VERSION
    now = datetime.now()
    record = {"case": case, "version": VERSION, "at": now.isoformat(timespec="seconds"), "ok": plan is not None,
              "seconds": round(seconds, 1), "retries": stats.retries, "errors": stats.errors, "error": error,
              "scores": score_plan(plan) if plan else None, "plan": plan}
    name = re.sub(r"[^a-z0-9]+", "-", case.lower()).strip("-")
    path = Path(folder) / VERSION / f"{name}_{now:%Y%m%d-%H%M%S}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=1), "utf-8")
    return path
