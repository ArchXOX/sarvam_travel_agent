"""Saves complete test runs so versions of the project can be compared later."""
import json
import re
from datetime import datetime
from pathlib import Path

from . import config
from .scoring import score_plan


def save_run(folder: str, case: str, plan: dict | None, seconds: float, stats, error: str = "",
             facts: str | None = None) -> Path:
    now = datetime.now()
    plan = {k: v for k, v in plan.items() if k != "ticket"} if plan else None
    record = {"case": case, "version": config.VERSION, "at": now.isoformat(timespec="seconds"),
              "ok": plan is not None, "seconds": round(seconds, 1), "retries": stats.retries,
              "errors": stats.errors, "error": error, "scores": score_plan(plan, facts) if plan else None,
              "facts": facts, "plan": plan}
    name = re.sub(r"[^a-z0-9]+", "-", case.lower()).strip("-")
    path = Path(folder) / config.VERSION / f"{name}_{now:%Y%m%d-%H%M%S}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=1), "utf-8")
    return path


def latest_runs(folder: str = "runs") -> dict[str, dict[str, dict]]:
    """{version: {case: newest run}}. Scores are worked out again, so old runs use today's rules."""
    result: dict[str, dict[str, dict]] = {}
    for file in sorted(Path(folder).glob("*/*.json")):
        run = json.loads(file.read_text("utf-8"))
        old = result.setdefault(run["version"], {}).get(run["case"])
        if old is None or run["at"] > old["at"]:
            if run["ok"]:
                run["scores"] = score_plan(run["plan"], run.get("facts"))
            result[run["version"]][run["case"]] = run
    return result
