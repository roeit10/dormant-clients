#!/usr/bin/env python3
"""Per-customer profile from sales.csv - who went quiet, measured against THEIR OWN rhythm.

For each client: first and last purchase, number of purchases (distinct months), total, the usual gap
between purchases (median), days since the last purchase, and what they bought.

Segments:
  לא לפנות        - a credit note in the last 12 months, or listed in --skip (a dispute, asked not to be contacted)
  קבוע שנרדם       - 3+ purchases, silent for more than --factor x their usual gap (and at least --min-days)
  קנה פעם-פעמיים   - 1-2 purchases, silent for more than --one-time-months
  פעיל            - everyone else
Score (for ranking who to contact first) = total x sqrt(number of purchases), shown with the reason.

Usage: python3 profile_customers.py <dir>/sales.csv [--today 2026-12-15] [--factor 2] [--min-days 45]
       [--one-time-months 6] [--skip "שם,שם"] [--top 15]
Writes <dir>/customers.json + <dir>/dormant.md and prints the summary.
"""
import argparse, csv, json, math
from collections import defaultdict
from datetime import date
from pathlib import Path
from statistics import median

ap = argparse.ArgumentParser()
ap.add_argument("sales"); ap.add_argument("--today", default=date.today().isoformat())
ap.add_argument("--factor", type=float, default=2.0); ap.add_argument("--min-days", type=int, default=45)
ap.add_argument("--one-time-months", type=int, default=6); ap.add_argument("--skip", default="")
ap.add_argument("--top", type=int, default=15)
a = ap.parse_args()
today = date.fromisoformat(a.today)
skip = {s.strip() for s in a.skip.split(",") if s.strip()}
by = defaultdict(list)
with open(a.sales, encoding="utf-8") as f:
    for r in csv.DictReader(f):
        if r["status"] in ("counted", "credit"):
            by[r["client"]].append((date.fromisoformat(r["date"]), float(r["amount_net"]), r["status"], r["item"]))



def months(days, every=False):
    """30 -> 'חודש', 61 -> 'חודשיים', 195 -> '6.4 חודשים' (rounded to a whole month when it is a rhythm)"""
    m = round(days / 30.4) if every else round(days / 30.4, 1)
    return "חודש" if m <= 1 else "חודשיים" if m == 2 else f"{m:g} חודשים"


custs = []
for c, rows in by.items():
    sales = [x for x in rows if x[2] == "counted"]
    credits = [x for x in rows if x[2] == "credit"]
    if not sales:
        continue
    mons = sorted({(d.year, d.month) for d, *_ in sales})
    firsts = sorted({min(d for d, *_ in sales if (d.year, d.month) == m) for m in mons})
    gaps = [(b - a_).days for a_, b in zip(firsts, firsts[1:])]
    gap = median(gaps) if gaps else None
    last = max(d for d, *_ in sales)
    silent = (today - last).days
    total = sum(x[1] for x in rows)
    items = []
    for _, _, _, it in sorted(sales, key=lambda x: x[0], reverse=True):
        if it and it not in items:
            items.append(it)
    recent_credit = [x for x in credits if (today - x[0]).days <= 365]
    n = len(mons)
    if c in skip or recent_credit:
        seg, why = "לא לפנות", ("זיכוי ב-" + recent_credit[-1][0].strftime("%d.%m.%y")) if recent_credit else "ביקשת לא לפנות"
    elif n >= 3 and gap and silent > max(a.factor * gap, a.min_days):
        seg, why = "קבוע שנרדם", f"קנה בערך כל {months(gap, True)}, ועכשיו {months(silent)} בלי"
    elif n <= 2 and silent > a.one_time_months * 30.4:
        seg, why = "קנה פעם-פעמיים", f"{n} {'רכישה' if n == 1 else 'רכישות'}, האחרונה לפני {months(silent)}"
    else:
        seg, why = "פעיל", f"אחרונה לפני {silent} ימים"
    score = round(total * math.sqrt(n))
    custs.append({"client": c, "segment": seg, "why": why, "purchases": n, "total": round(total),
                  "first": firsts[0].isoformat(), "last": last.isoformat(), "days_silent": silent,
                  "usual_gap_days": gap, "items": items[:3], "score": score,
                  "credits": [{"date": x[0].isoformat(), "amount": x[1], "item": x[3]} for x in credits]})

order = {"קבוע שנרדם": 0, "קנה פעם-פעמיים": 1, "לא לפנות": 2, "פעיל": 3}
custs.sort(key=lambda x: (order[x["segment"]], -x["score"]))
out = Path(a.sales).parent
(out / "customers.json").write_text(json.dumps(custs, ensure_ascii=False, indent=1), encoding="utf-8")
dorm = [x for x in custs if x["segment"] in ("קבוע שנרדם", "קנה פעם-פעמיים")]
short = sorted(dorm, key=lambda x: -x["score"])[: a.top]
lines = [f"# לקוחות רדומים · נכון ל-{today.strftime('%d.%m.%Y')}", "",
         f"{len(custs)} לקוחות · {sum(1 for x in custs if x['segment'] == 'פעיל')} פעילים · "
         f"{len(dorm)} רדומים · {sum(1 for x in custs if x['segment'] == 'לא לפנות')} לא לפנות", "",
         f"**שווים יחד (מה שהם קנו בעבר):** {sum(x['total'] for x in dorm):,} ₪", "",
         "| # | לקוח | סוג | למה | קנה | סה\"כ | אחרונה |", "|---|---|---|---|---|---|---|"]
for i, x in enumerate(short, 1):
    lines.append(f"| {i} | {x['client']} | {x['segment']} | {x['why']} | {' · '.join(x['items'][:2])} | "
                 f"{x['total']:,} ₪ | {date.fromisoformat(x['last']).strftime('%m.%y')} |")
nc = [x for x in custs if x["segment"] == "לא לפנות"]
if nc:
    lines += ["", "## לא לפנות", ""] + [f"- {x['client']} - {x['why']}" for x in nc]
(out / "dormant.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print("\n".join(lines))
print(f"\nנכתב: {out / 'customers.json'} · {out / 'dormant.md'}")
