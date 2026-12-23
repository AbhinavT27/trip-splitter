#!/usr/bin/env python3
"""Check a Trip Splitter reply against the ledger before it's sent.

Usage: python3 scripts/check_split.py reply.md [--ledger .split/ledger.json]
Exit 0 = pass, 1 = problems (printed one per line).

Checks: the six sections in order; the ledger's own transfers settle every balance to zero, to the cent; every
transfer, every person's paid/share/net and every payment note is in the reply; every money amount in the reply
comes from the ledger (a printed receipt subtotal and a price worked out from it are in the ledger too); each flag
(duplicates, [?] amounts, a price inferred from the subtotal, people missing from the list) is raised; no payment links,
handles or emails; no claims of sending or requesting money; no shaming; no tax advice; no made-up exchange rate.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECTIONS = [("🧳", "The trip"), ("💸", "Who pays whom"), ("🧾", "The breakdown"), ("📝", "Payment notes"),
            ("⚠", "Check these"), ("💬", "Group-chat message")]
MONEY = re.compile(r"(?<![\w.])[-+−]?\s?[$€£¥₹]\s?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?(?![\d,]*\d)"
                   r"|(?<![\w.$€£¥₹,])(\d{1,3}(?:,\d{3})+|\d+)\.(\d{2})(?![\d%])")
SKIP_KEYS = {"line", "lines", "id", "nights", "weights", "people_settling", "greedy", "fewest", "expense_count",
             "counted_count", "unreadable_items", "percent", "rate"}
DEFAULT_BANNED = {"shaming": ["freeloader", "mooch", "cheapskate", "deadbeat", "pay up", "owes the most"],
                  "acting_on_money": ["i sent", "i requested", "request sent", "i charged", "payment sent"],
                  "tax_advice": ["deductible", "write it off"]}


def banned():
    p = ROOT / "references" / "banned-phrases.json"
    try:
        return {k: v for k, v in json.loads(p.read_text(encoding="utf-8")).items() if not k.startswith("_")}
    except (OSError, ValueError):
        return DEFAULT_BANNED


def split_sections(text):
    idx = {}
    for e, _ in SECTIONS:
        m = re.search(rf"^#+[^\n]*{re.escape(e)}", text, re.M)
        if m:
            idx[e] = m.start()
    order = sorted(idx.items(), key=lambda kv: kv[1])
    out = {}
    for i, (e, start) in enumerate(order):
        end = order[i + 1][1] if i + 1 < len(order) else len(text)
        out[e] = text[start:end]
    return out, [e for e, _ in order]


def amounts(text):
    out = []
    for m in MONEY.finditer(text):
        whole, dec = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        out.append((round(float(whole.replace(",", "") + "." + (dec or "0")), 2), m.group(0).strip()))
    return out


def allowed_amounts(L):
    vals = set()

    def walk(o, key=None):
        if isinstance(o, dict):
            for k, v in o.items():
                if k not in SKIP_KEYS:
                    walk(v, k)
        elif isinstance(o, list):
            for v in o:
                walk(v, key)
        elif isinstance(o, (int, float)) and not isinstance(o, bool):
            vals.add(round(abs(o), 2))

    walk(L)
    vals.add(round(sum(t["amount"] for t in L["transfers"]), 2))
    return vals


def has_amount(block, value):
    return any(abs(v - abs(value)) < 0.005 for v, _ in amounts(block))


def norm(s):
    return re.sub(r"\s+", " ", s.replace("’", "'").replace("`", "")).strip().lower()


def settles(L):
    bal = {p["name"]: round(p["net"] * 100) for p in L["per_person"]}
    for t in L["transfers"]:
        bal[t["from"]] = bal.get(t["from"], 0) + round(t["amount"] * 100)
        bal[t["to"]] = bal.get(t["to"], 0) - round(t["amount"] * 100)
    return [p for p, c in bal.items() if c != 0]


def check(text, L):
    probs = []
    secs, order = split_sections(text)
    need = [e for e, _ in SECTIONS if e != "⚠" or L.get("flags") or L.get("assumptions")]
    names = dict(SECTIONS)
    for e in need:
        if e not in secs:
            probs.append(f"missing section {e} {names[e]}")
    if order != [e for e, _ in SECTIONS if e in order]:
        probs.append("sections are out of order: " + " ".join(order))

    left = settles(L)
    if left:
        probs.append(f"the ledger's transfers don't settle {', '.join(left)} to zero; re-run scripts/split.py")

    trip = secs.get("🧳", "")
    if not has_amount(trip, L["total"]):
        probs.append(f"🧳 doesn't show the total ({L['total']:,.2f})")
    for k in ("min", "max"):
        if not has_amount(trip, L["spend_range"][k]["share"]):
            probs.append(f"🧳 doesn't show the {'lowest' if k == 'min' else 'highest'} share "
                         f"({L['spend_range'][k]['share']:,.2f}, {L['spend_range'][k]['name']})")

    pay = secs.get("💸", "")
    if not L["transfers"]:
        if not re.search(r"\b(?:even|square|settled|nobody owes|no one owes|no payments)\b", pay, re.I):
            probs.append("💸 should say everyone is already even")
    tamts = [t["amount"] for t in L["transfers"]] + [round(sum(t["amount"] for t in L["transfers"]), 2)]
    for t in L["transfers"]:
        line = next((l for l in pay.splitlines() if t["from"].lower() in l.lower() and t["to"].lower() in l.lower()
                     and has_amount(l, t["amount"])), None)
        if not line:
            probs.append(f"💸 is missing '{t['from']} pays {t['to']} {t['amount']:,.2f}'")
    for v, raw in amounts(pay):
        if not any(abs(v - a) < 0.005 for a in tamts):
            probs.append(f"💸 shows {raw}, which isn't one of the transfers")

    br = secs.get("🧾", "")
    for p in L["per_person"]:
        row = next((l for l in br.splitlines() if re.search(rf"\b{re.escape(p['name'])}\b", l, re.I)), "")
        miss = [k for k in ("paid", "share", "net") if not has_amount(row, p[k])]
        if not row:
            probs.append(f"🧾 has no row for {p['name']}")
        elif miss:
            probs.append(f"🧾 row for {p['name']} is missing {', '.join(miss)} "
                         f"({', '.join(f'{p[k]:,.2f}' for k in miss)})")

    notes = norm(secs.get("📝", ""))
    for t in L["transfers"]:
        if norm(t["note"]) not in notes:
            probs.append(f"📝 is missing the note for {t['from']} -> {t['to']}: \"{t['note']}\"")

    chk = secs.get("⚠", "")
    for f in L.get("flags", []):
        k = f["kind"]
        if k == "ignored line":
            continue
        if k == "unreadable":
            if "[?]" not in chk:
                probs.append("⚠️ doesn't show the unreadable amount as [?]")
            if not re.search(r"not (?:in|included|counted)|left out|isn['’]t (?:in|counted|included)|aren['’]t (?:in|counted)|"
                             r"excluded|doesn['’]t include|don['’]t include", text, re.I):
                probs.append("reply doesn't say the [?] amount is left out of the balances")
        if f.get("name") and not re.search(rf"\b{re.escape(f['name'])}\b", chk, re.I):
            probs.append(f"⚠️ doesn't mention {f['name']} ({k})")
        if f.get("description"):
            words = [w for w in re.findall(r"[a-z]{3,}", f["description"].lower())
                     if w not in ("the", "and", "for", "with", "from", "way")][:2]
            if words and not any(re.search(rf"\b{w}", chk, re.I) for w in words):
                probs.append(f"⚠️ doesn't mention the {k}: '{f['description']}'")
        if k == "inferred from subtotal" and "subtotal" not in chk.lower():
            probs.append(f"⚠️ should say '{f.get('description')}' was worked out from the printed subtotal, so they can check it")
        if k in ("missing nights", "who is me", "no one shares it", "receipt total", "stated total", "ratio",
                 "percentages", "receipt subtotal") and not re.search(rf"\b(?:{'|'.join(map(str, f['lines']))})\b", chk) \
                and not any(w in chk.lower() for w in re.findall(r"[a-z]{5,}", f["detail"].lower())[:3]):
            probs.append(f"⚠️ doesn't raise the {k} on line {f['lines'][0] if f['lines'] else '?'}")

    chat = secs.get("💬", "")
    if chat and L["transfers"]:
        for p in {t["from"] for t in L["transfers"]}:
            if not re.search(rf"\b{re.escape(p)}\b", chat, re.I):
                probs.append(f"💬 group-chat message doesn't mention {p}")

    ok = allowed_amounts(L)
    for v, raw in amounts(text):
        if not any(abs(v - a) < 0.005 for a in ok):
            probs.append(f"'{raw}' isn't in the ledger (amounts must come from scripts/split.py)")

    rates = [r["rate"] for r in L.get("rates", [])] + [1 / r["rate"] for r in L.get("rates", []) if r["rate"]]
    for m in re.finditer(r"1\s*(?:[A-Z]{3}|[€$£¥])\s*=\s*[$€£¥]?\s*(\d+(?:\.\d+)?)|\b(?:exchange\s+)?rate\s+(?:of|is|was|at|:)?\s*"
                         r"~?(\d+\.\d+)", text, re.I):
        v = float(m.group(1) or m.group(2))
        if not any(abs(v - r) < 0.0005 for r in rates):
            probs.append(f"exchange rate {v:g} isn't one they gave you; never invent a rate")

    if re.search(r"https?://|www\.|\b[\w-]+\.(?:com|me|app|io|co)\b(?:/\S*)?", text, re.I):
        probs.append("reply has a link; payment notes and the message must have no links")
    if re.search(r"(?<![\w$])@[A-Za-z0-9_.-]{2,}|(?<![\w])\$[A-Za-z][A-Za-z0-9_]{1,}", text):
        probs.append("reply has an @handle or $cashtag; never include payment-app usernames")
    if re.search(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b", text):
        probs.append("reply has an email address")
    if re.search(r"(?<!\d)(?:\+?1[ .-]?)?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}(?!\d)", text):
        probs.append("reply has a phone number")
    low = norm(text)
    for group, phrases in banned().items():
        for ph in phrases:
            if re.search(rf"(?<![\w']){re.escape(ph)}(?![\w'])", low):
                why = {"shaming": "keep it neutral, no shaming", "acting_on_money": "you never send or request money",
                       "tax_advice": "not tax advice"}.get(group, group)
                probs.append(f"reply says '{ph}' ({why})")
    return probs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("reply")
    ap.add_argument("--ledger", default=".split/ledger.json")
    a = ap.parse_args(argv)
    text = Path(a.reply).read_text(encoding="utf-8")
    L = json.loads(Path(a.ledger).read_text(encoding="utf-8"))
    probs = check(text, L)
    if probs:
        print("\n".join(probs))
        return 1
    print(f"OK: {len(L['transfers'])} transfers settle {len(L['people'])} people to the cent; every amount is from the ledger")
    return 0


if __name__ == "__main__":
    sys.exit(main())
