#!/usr/bin/env python3
"""Check every reactivation message before the user sees it.

messages.json: [{"client": "...", "type": "check-in" | "offer", "offer": "<service from business.md>", "text": "..."}]

Rejects (❌):
- a message to a client marked "לא לפנות" in customers.json
- more than 70 words, no question, or more than one question
- a discount / price / "רק היום" in the first message
- guilt: "לא שמענו ממך", "נעלמת", "התגעגענו", "מה קרה", "שכחת אותנו"
- "רק רציתי לעשות follow up", "מקווה שהכל טוב" - empty openers
- no reference to what they bought (one word from their past items must appear)
- an offer of a service that is not in business.md (when --services is given)
- with --no-notice (customers never agreed to / were never told about marketing): any "offer", even one marked
  "פרסומת" - the label does not make it lawful. Only check-ins pass
- an "offer" (customers were told) that does not start with "פרסומת" or has no way to opt out
- a "check-in" that sells: names the service in its "offer" field, or uses offer wording
- a long dash

Usage: python3 check_messages.py <dir>/messages.json <dir>/customers.json [--services context/business.md] [--no-notice]
"""
import argparse, json, re, sys
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("messages"); ap.add_argument("customers")
ap.add_argument("--services"); ap.add_argument("--no-notice", action="store_true")
a = ap.parse_args()
msgs = json.loads(Path(a.messages).read_text(encoding="utf-8"))
cust = {c["client"]: c for c in json.loads(Path(a.customers).read_text(encoding="utf-8"))}
services = Path(a.services).read_text(encoding="utf-8") if a.services else ""
GUILT = re.compile(r"לא שמענו ממך|לא שמעתי ממך|נעלמת|התגעגענו|מה קרה|שכחת אותנו|מזמן לא")
EMPTY = re.compile(r"follow ?up|פולואפ|מקווה שהכל טוב|רק רציתי")
DISCOUNT = re.compile(r"הנחה|מבצע|רק היום|\d+\s*%|₪|ש\"ח|ש״ח|במחיר מיוחד|חינם")
OPTOUT = re.compile(r"הסר|לא רלוונטי|לא מעוניינ|לא להמשיך")
SELL = re.compile(r"התחלנו ל|הוספנו|שירות חדש|חדש אצלנו|אנחנו מציעים|רוצ(?:ה|ים) שאשלח|לשלוח (?:לך|לכם) (?:דוגמה|הצעה)|הצעת מחיר")
STOP = {"עיצוב", "של", "את", "עם", "חודשי", "ריטיינר", "ו", "ל"}
bad = 0
for m in msgs:
    c, t = m.get("client"), (m.get("text") or "").strip()
    p = cust.get(c)
    issues = []
    if not p:
        issues.append("❌ הלקוח לא נמצא ב-customers.json")
    elif p["segment"] == "לא לפנות":
        issues.append(f"❌ מסומן 'לא לפנות' ({p['why']}) - בלי הודעה")
    words = len(t.split())
    if words > 70: issues.append(f"❌ {words} מילים - עד 70")
    q = t.count("?")
    if q == 0: issues.append("❌ אין שאלה")
    if q > 1: issues.append(f"❌ {q} שאלות - שאלה אחת")
    if DISCOUNT.search(t): issues.append("❌ הנחה / מחיר בפנייה הראשונה")
    if GUILT.search(t): issues.append("❌ אשמה ('לא שמענו ממך', 'נעלמת') - בלי")
    if EMPTY.search(t): issues.append("❌ פתיח ריק ('רק רציתי', 'מקווה שהכל טוב')")
    if "—" in t or "–" in t: issues.append("❌ קו מפריד ארוך")
    if p:
        words_past = {w for it in p["items"] for w in re.findall(r"[\w\"״]+", it) if len(w) > 2 and w not in STOP}
        if words_past and not any(w in t for w in words_past):
            issues.append("❌ לא מוזכר מה הלקוח קנה (" + " / ".join(p["items"][:2]) + ")")
    if m.get("type") == "offer":
        if services and m.get("offer") and m["offer"] not in services:
            issues.append(f"❌ השירות '{m['offer']}' לא מופיע ב-business.md")
        if a.no_notice:
            issues.append("❌ הצעה ללקוח שלא הסכים ולא קיבל הודעה על שיווק - אסור גם עם 'פרסומת'. לכתוב כבדיקה בלי הצעה")
        elif not (t.startswith("פרסומת") and OPTOUT.search(t)):
            issues.append("❌ הצעה בלי 'פרסומת' בהתחלה + דרך להסיר")
    else:
        svc = re.sub(r"\s*\(.*?\)", "", m.get("offer") or "").strip()
        core = " ".join(svc.split()[:2])
        if SELL.search(t) or (len(core.split()) == 2 and core in t and core not in " ".join(p["items"] if p else [])):
            issues.append("❌ בדיקה שמציעה שירות - להוריד את ההצעה מההודעה")
    if issues:
        bad += sum(1 for i in issues if i.startswith("❌"))
        print(f"{c} ({m.get('type')}):")
        for i in issues: print("   " + i)
print(f"\nנבדקו {len(msgs)} הודעות · {bad} לתיקון חובה")
sys.exit(1 if bad else 0)
