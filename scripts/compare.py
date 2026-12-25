"""Turn saved runs into a table by version.  Usage: python -m scripts.compare"""
import json
from collections import defaultdict
from pathlib import Path

COLUMNS = [("stops_written_pct", "Stops written %"), ("in_language_pct", "Right script %"),
           ("repeated_sights", "Repeated sights"), ("overlaps", "Overlaps"),
           ("visits_outside_hours", "Outside hours"), ("unsupported_train_numbers", "Unsupported train numbers")]


def table(folder: str = "runs") -> str:
    latest: dict[tuple, dict] = {}
    for f in Path(folder).glob("*/*.json"):
        r = json.loads(f.read_text("utf-8"))
        key = (r["version"], r["case"])
        if key not in latest or r["at"] > latest[key]["at"]:
            latest[key] = r
    versions = defaultdict(dict)
    for (version, case), r in latest.items():
        versions[version][case] = r
    if not versions:
        return "No saved runs yet. Run: python -m scripts.record"
    # Only trips that every version has run, so the comparison is fair.
    shared = set.intersection(*(set(v) for v in versions.values()))
    if not shared:
        return "These versions have no test trips in common."
    lines = [f"Averages over the {len(shared)} test trips that every version ran (latest run of each).", "",
             "| Version | Finished | Seconds | Retries | " + " | ".join(c[1] for c in COLUMNS) + " |",
             "|" + "---|" * (4 + len(COLUMNS))]

    def mean(values):
        return f"{sum(values) / len(values):.1f}" if values else "-"

    for version in sorted(versions):
        runs = [versions[version][c] for c in shared]
        done = [r for r in runs if r["ok"]]
        cells = [version, f"{len(done)}/{len(runs)}", mean([r["seconds"] for r in done]),
                 mean([r["retries"] for r in runs])] + [mean([r["scores"][k] for r in done]) for k, _ in COLUMNS]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


if __name__ == "__main__":
    text = table()
    print(text)
    if Path("runs").exists():
        Path("runs/RESULTS.md").write_text(text + "\n", "utf-8")
