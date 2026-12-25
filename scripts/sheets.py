"""Make easy-to-read pages for people to rate.  Usage: python -m scripts.sheets

Pages go in the to_rate folder and do not say which version they came from, so ratings are fair.
Type the answers into runs/ratings.csv, which this script prepares.
"""
import csv
from html import escape
from pathlib import Path

from app.recording import latest_runs
from scripts.compare import QUESTIONS

ASK = ["Is the travel advice correct?", "Are the costs realistic?", "Does the language sound natural?",
       "Is there enough useful detail?", "Could you follow this plan easily?"]
STYLE = ("body{font:17px/1.6 system-ui,'Noto Sans',sans-serif;max-width:760px;margin:30px auto;padding:0 16px;"
         "color:#17302e}h2{margin-top:32px}.t{color:#0b6b62;font-weight:700}.s{color:#5b706d;font-size:15px}"
         "td{padding:4px 16px 4px 0}section{background:#eef5f3;padding:14px 20px;border-radius:10px}")


def page(plan: dict, code: str) -> str:
    o, e = plan["o"], lambda v: escape(str(v or ""))
    rtl = ' dir="rtl"' if plan["q"]["lang"] == "Urdu" else ""
    out = [f'<!doctype html><meta charset="utf-8"><title>{code}</title><style>{STYLE}</style>',
           f"<section><b>Page {code}.</b> Please answer each question from 1 (bad) to 5 (very good):<ol>",
           "".join(f"<li>{q}</li>" for q in ASK), "</ol>Then tell us the worst mistake you noticed.</section>",
           f"<main{rtl}><h1>{e(o.get('title'))}</h1><p>{e(o.get('summary'))}</p>"]
    for g in o.get("getting_there") or []:
        out.append(f"<p><b>{e(g.get('mode'))}: {e(g.get('option'))}</b> <span class=s>{e(g.get('duration'))} · "
                   f"{e(g.get('fare'))}</span><br>{e(g.get('how'))}</p>")
    out.append(f"<p>{e(o.get('recommended_mode'))}</p><p><b>{e(plan['hotels'][0]['title'])}</b><br>"
               f"{e(o.get('hotel_reason'))}</p>")
    for i, d in enumerate(plan["days"], 1):
        out.append(f"<h2>{i}. {e(d['title'])}</h2>")
        for s in d["slots"]:
            extra = " · ".join(e(x) for x in (s["travel"], s["dish"], s["price"], s["fee"], s["tip"]) if x)
            out.append(f"<p><span class=t>{e(s['at'])}</span> <b>{e(s['name'])}</b><br>{e(s['activity'])}<br>"
                       f"<span class=s>{extra}</span></p>")
    costs = "".join(f"<tr><td>{e(c.get('item'))}<td>{e(c.get('amount'))}" for c in o.get("costs") or [])
    return "".join(out) + f"<h2>₹</h2><table>{costs}</table></main>"


def main(folder: str = "runs", target: str = "to_rate") -> int:
    path = Path(folder) / "ratings.csv"
    fields = ["code", "version", "case", "rater", *QUESTIONS, "worst_mistake"]
    rows = []
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
    known = {(r["version"], r["case"]) for r in rows}
    number = max((int(r["code"][1:]) for r in rows), default=0)
    Path(target).mkdir(exist_ok=True)
    for version, cases in sorted(latest_runs(folder).items()):
        for case, run in sorted(cases.items()):
            if run["ok"] and (version, case) not in known:
                number += 1
                code = f"P{number:03d}"
                rows.append({"code": code, "version": version, "case": case})
                name = f"{run['plan']['q']['lang']}_{code}.html"
                (Path(target) / name).write_text(page(run["plan"], code), "utf-8")
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fields, restval="")
        writer.writeheader()
        writer.writerows(rows)
    return number


if __name__ == "__main__":
    print(f"{main()} plans are listed in runs/ratings.csv. New pages are in the to_rate folder.")
