"""Turn saved runs and ratings into a table.  Usage: python -m scripts.compare"""
import csv
from pathlib import Path

from app.recording import latest_runs

ROWS = [("stops_written_pct", "Stops written % (higher is better)"),
        ("stops_in_language_pct", "Stops in the right script % (higher is better)"),
        ("overview_in_language_pct", "Overview in the right script % (higher is better)"),
        ("repeated_sights", "Repeated sights"), ("cost_problems", "Cost mistakes"),
        ("odd_flights", "Flights suggested for short trips"),
        ("unsupported_names", "Names not found in the search results"),
        ("unsupported_trains", "Train numbers not found in the search results"),
        ("far_meals", "Meals over 40 minutes away"), ("idle_gaps", "Empty gaps over 90 minutes"),
        ("overlaps", "Overlapping stops"), ("closed_visits", "Visits while closed")]
QUESTIONS = ["travel", "costs", "language", "detail", "easy_to_follow"]


def mean(values) -> str:
    values = [v for v in values if v is not None]
    return f"{sum(values) / len(values):.2f}".rstrip("0").rstrip(".") if values else "-"


def ratings(folder: str, shared: set[str]) -> dict[str, list[dict]]:
    path, result = Path(folder) / "ratings.csv", {}
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                if row["case"] in shared and all((row.get(q) or "").strip() in "12345" and row[q].strip()
                                                 for q in QUESTIONS):
                    result.setdefault(row["version"], []).append(row)
    return result


def table(folder: str = "runs") -> str:
    versions = latest_runs(folder)
    if not versions:
        return "No saved runs yet. Run: python -m scripts.record"
    shared = set.intersection(*(set(v) for v in versions.values()))
    if not shared:
        return "These versions have no test trips in common."
    names = sorted(versions)
    runs = {v: [versions[v][c] for c in sorted(shared)] for v in names}
    done = {v: [r for r in runs[v] if r["ok"]] for v in names}
    rated = ratings(folder, shared)

    def row(label, value):
        return f"| {label} | " + " | ".join(value(v) for v in names) + " |"

    lines = [f"Averages per trip over the {len(shared)} test trips that every version ran.", "",
             row("", str), "|" + "---|" * (len(names) + 1),
             row("Trips finished", lambda v: f"{len(done[v])}/{len(runs[v])}"),
             row("Seconds", lambda v: mean([r["seconds"] for r in done[v]])),
             row("Retries", lambda v: mean([r["retries"] for r in runs[v]]))]
    for key, label in ROWS:
        lines.append(row(label, lambda v: mean([r["scores"][key] for r in done[v]])))
    for q in QUESTIONS if rated else []:
        lines.append(row(f"People's rating: {q.replace('_', ' ')} (1-5)",
                         lambda v: mean([int(r[q]) for r in rated.get(v, [])])))
    if rated:
        lines.append(row("Ratings collected", lambda v: str(len(rated.get(v, [])))))
    return "\n".join(lines)


def worst(folder: str = "runs") -> str:
    """The trips with the most problems in the newest version."""
    versions = latest_runs(folder)
    if not versions:
        return ""
    version = sorted(versions)[-1]
    lines = []
    for case, r in versions[version].items():
        if not r["ok"]:
            lines.append((99, f"{case}: FAILED, {r['error']}"))
            continue
        found = [(label, r["scores"][k]) for k, label in ROWS if not k.endswith("_pct") and r["scores"][k]]
        if found:
            lines.append((sum(n for _, n in found), f"{case}: " + ", ".join(f"{a.lower()} {n}" for a, n in found)))
    top = [text for _, text in sorted(lines, reverse=True)[:10]]
    return f"Trips to look at first ({version}):\n" + "\n".join(f"- {t}" for t in top) if top else ""


if __name__ == "__main__":
    text = table()
    print(text + "\n\n" + worst())
    if Path("runs").exists():
        Path("runs/RESULTS.md").write_text(text + "\n\n" + worst() + "\n", "utf-8")
