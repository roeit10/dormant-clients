#!/usr/bin/env python3
"""An invoicing-system export (iCount, Morning, Rivhit, Excel saved as CSV) -> one clean sales list.

Each deal is counted ONCE. The classic mistake: one deal = חשבון עסקה + חשבונית מס + קבלה = three rows.
  counted:  חשבונית מס, חשבונית מס קבלה (licensed dealer / company) · קבלה (only with --exempt)
  minus:    חשבונית זיכוי (negative) - and the client is flagged
  excluded: קבלה (licensed), חשבון עסקה / דרישת תשלום, הצעת מחיר / הזמנה, anything cancelled (מבוטל)
  review:   a receipt with no invoice for the same client and amount (licensed dealer)
Client names are merged only when certain: spaces, בע"מ / בע״מ / בעמ.

The column mapping comes from map.json (written by Claude after the user confirmed it):
  {"date": "תאריך", "client": "שם לקוח", "doc_type": "סוג מסמך", "amount_net": "סכום לפני מע\"מ",
   "total": "", "item": "תיאור"}
If there is no before-VAT column, set "amount_net": "" and "total": "<col>" - amounts are divided by 1.18
(not for --exempt).

Usage: python3 normalize_export.py <export.csv> [more.csv ...] --map map.json --out <dir> [--exempt]
Writes <dir>/sales.csv (date, client, amount_net, doc_type, status, item) and prints coverage.
"""
import argparse, csv, json, re, sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

COUNT = {"חשבונית מס", "חשבונית מס קבלה", "חשבונית מס/קבלה", "חשבונית מס-קבלה", "tax invoice", "tax invoice receipt"}
CREDIT = {"חשבונית זיכוי", "זיכוי", "credit note"}
RECEIPT = {"קבלה", "receipt"}
EXCLUDE_WORDS = ("חשבון עסקה", "דרישת תשלום", "הצעת מחיר", "הזמנה", "proforma", "quote", "מבוטל", "בוטל", "canceled", "cancelled")


def norm_name(s):
    s = re.sub(r"\s+", " ", (s or "").strip())
    return re.sub(r"\s*בע[\"״']?מ\s*$", ' בע"מ', s).strip()


def num(s):
    s = (s or "").replace(",", "").replace("₪", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def parse_date(s):
    s = (s or "").strip()[:10]
    for f in ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            pass
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+"); ap.add_argument("--map", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--exempt", action="store_true")
    a = ap.parse_args()
    mp = json.loads(Path(a.map).read_text(encoding="utf-8"))
    rows = []
    for f in a.files:
        with open(f, encoding="utf-8-sig", newline="") as fh:
            rows += list(csv.DictReader(fh))
    out, cov, bad_date = [], defaultdict(int), 0
    invoices = defaultdict(list)
    parsed = []
    for r in rows:
        d = parse_date(r.get(mp["date"], ""))
        if not d:
            bad_date += 1; continue
        t = (r.get(mp["doc_type"]) or "").strip()
        client = norm_name(r.get(mp["client"]))
        amt = num(r.get(mp.get("amount_net") or "", ""))
        if amt is None and mp.get("total"):
            tot = num(r.get(mp["total"], ""))
            amt = None if tot is None else (tot if a.exempt else round(tot / 1.18, 2))
        item = (r.get(mp.get("item") or "", "") or "").strip()
        parsed.append((d, client, amt or 0.0, t, item))
        if t in COUNT:
            invoices[client].append(abs(amt or 0))
    for d, client, amt, t, item in parsed:
        tl = t.lower()
        if any(w in t or w in tl for w in EXCLUDE_WORDS):
            status = "excluded"
        elif t in CREDIT or "זיכוי" in t:
            status, amt = "credit", -abs(amt)
        elif t in COUNT:
            status = "counted"
        elif t in RECEIPT:
            status = "counted" if a.exempt else ("excluded" if abs(amt) in invoices.get(client, []) else "review")
        else:
            status = "review"
        cov[status] += 1
        out.append({"date": d.isoformat(), "client": client, "amount_net": amt, "doc_type": t, "status": status, "item": item})
    o = Path(a.out); o.mkdir(parents=True, exist_ok=True)
    with open(o / "sales.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["date", "client", "amount_net", "doc_type", "status", "item"]); w.writeheader(); w.writerows(out)
    raw_names = {(r.get(mp["client"]) or "").strip() for r in rows}
    merged = len(raw_names) - len({norm_name(n) for n in raw_names})
    dates = [x["date"] for x in out]
    blind = sum(x["amount_net"] for x in out if x["amount_net"] > 0)
    real = sum(x["amount_net"] for x in out if x["status"] in ("counted", "credit"))
    print(f"כיסוי: {len(rows)} שורות · {cov['counted']} נספרו · {cov['credit']} זיכויים · {cov['excluded']} לא נספרו "
          f"(קבלות כפולות, חשבונות עסקה, הצעות, מבוטלים) · {cov['review']} לבדיקה · {bad_date} בלי תאריך")
    print(f"טווח: {min(dates)} עד {max(dates)} · שמות שאוחדו: {merged}")
    print(f"סכום עיוור של העמודה: {blind:,.0f} ₪ · סכום נכון (עסקה פעם אחת): {real:,.0f} ₪")
    print(f"נכתב: {o / 'sales.csv'}")


if __name__ == "__main__":
    main()
