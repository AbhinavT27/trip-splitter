#!/usr/bin/env python3
"""Split shared trip costs: receipts + who paid + who joined -> who owes whom, in the fewest payments, to the cent.

Usage:
  python3 scripts/split.py expenses.txt          # writes .split/ledger.json, prints a digest
  python3 scripts/split.py --demo                # the made-up Tahoe weekend in samples/
  python3 scripts/split.py expenses.txt --out .split

Input is plain text (see references/input-format.md):
  Trip: Tahoe weekend
  People: Sam, Jess, Leo, Mia
  Nights: Sam 3, Jess 3, Leo 2, Mia 3
  Cabin (Airbnb) $642 paid by Sam, by nights
  Dinner 118.40 Jess paid, not Leo
  gas $60 Sam, split between Sam Leo
  Kayak refund (30.00) to Mia, everyone
  Groceries paid by Mia, itemized:
    - Steaks 46.00 not Leo
    - Tax 3.24                      <- tax/tip/fees split in proportion to each person's items
or a pasted table (| or tab or comma separated) with columns like What / Amount / Paid by / Split.

All math is in whole cents. Nothing is guessed: an unreadable amount ([?]) or a missing payer is left out of the
balances and flagged; two currencies without a stated rate stop the run (exit 2). Standard library only.
"""
import argparse
import csv
import io
import json
import re
import sys
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from difflib import SequenceMatcher
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CODES = ("USD", "EUR", "GBP", "CAD", "AUD", "NZD", "MXN", "JPY", "INR", "CHF")
SYMBOLS = {"€": "EUR", "£": "GBP", "¥": "JPY", "₹": "INR"}
DOLLAR_CODES = {"USD", "CAD", "AUD", "NZD", "MXN"}
SHOW_SYMBOL = {"USD": "$", "CAD": "$", "AUD": "$", "NZD": "$", "MXN": "$", "EUR": "€", "GBP": "£", "JPY": "¥", "INR": "₹"}
ROUNDING_RULE = ("Shares are worked out in whole cents and rounded down; the leftover cents from an uneven split go one at a "
                 "time to the people in that expense who didn't pay it, taking turns in People-list order across the whole trip.")

NAME = r"[A-Za-z][A-Za-z'’-]*"
AMT = re.compile(
    r"(?P<open>\()?[ \t]*"
    r"(?:(?<![\w])(?P<neg>[-−])(?=[$€£¥₹\d]))?"
    r"(?P<sym>[$€£¥₹])?[ \t]*"
    r"(?:(?P<code1>USD|EUR|GBP|CAD|AUD|NZD|MXN|JPY|INR|CHF)[ \t]*)?"
    r"(?:(?P<neg2>[-−]))?"
    r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)"
    r"(?![\d.,]\d)"
    r"(?:[ \t]*(?P<code2>USD|EUR|GBP|CAD|AUD|NZD|MXN|JPY|INR|CHF)\b)?"
    r"[ \t]*(?P<close>\))?")
UNREADABLE = re.compile(r"[$€£¥₹]?\s*\[\s*\?\s*\]|[$€£¥]\s*\?{1,3}(?!\w)|\?\?\?")
HEADER = re.compile(r"^\s*(trip|title|name|people|who|group|friends|crew|travelers|travellers|nights|days|currency|rate|"
                    r"exchange rate|fx|me|i am|i'm)\s*[:=]\s*(.*)$", re.I)
BULLET = re.compile(r"^\s*(?:[-*•+]|\d{1,2}[.)])\s+")
NUM_DATE = re.compile(r"^\s*(?:\d{4}-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}(?:/\d{2,4})?)\s*[:,\-–]?\s*")
MONTH_DATE = re.compile(r"^\s*(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?"
                        r"(?:,?\s*\d{4})?\s*[:,\-–]?\s*", re.I)
DAY_DATE = re.compile(r"^\s*(?:mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*\.?\s*(?:[:,\-–]\s*|(?=\d{1,2}/\d))", re.I)
EVERYONE = re.compile(r"\b(?:everyone|everybody|all of us|all \d+|all|the group|whole group|group|evenly|even split|"
                      r"split evenly|the house|us)\b", re.I)
NIGHTS_KW = re.compile(r"\b(?:by|per)\s+(?:the\s+)?nights?\b|\bby nights stayed\b|\bnightly split\b", re.I)
LODGING = re.compile(r"\b(?:airbnb|vrbo|hotel|motel|hostel|cabin|condo|rental house|beach house|lodging|lodge|inn|"
                     r"campsite|resort|stay)\b", re.I)
SUBTOTAL_LINE = re.compile(r"^\s*(?:items?\s+)?sub[\s-]?totals?\b", re.I)
TOTAL_LINE = re.compile(r"^\s*(?:grand\s+)?totals?\b(?!\s+(?:tax|tip))", re.I)
PROPORTIONAL = re.compile(r"^\s*(?:sales\s+)?(?:tax(?:es)?|tip|tips|gratuity|service(?:\s+(?:charge|fee))?|fees?|"
                          r"delivery fee|discount|coupon|promo)\b", re.I)
SPLIT_WORDS = r"(?:between|among|amongst|just|only|with|for|split|shared by|split by|split with|not|except|minus|" \
              r"without|but|excluding|exclude|excl\.?|no)"
STOP = {w.lower() for w in """
Airbnb Vrbo Uber Lyft Venmo Zelle Paypal Cash App Gas Dinner Lunch Breakfast Brunch Groceries Grocery Tickets Ticket
Everyone Everybody All Split Paid Not Except Just Only Between Among And The With For Refund Tax Tip Total Me I We Us Our
Hotel Cabin Rental Car Parking Drinks Snacks Food Coffee Fee Fees Monday Tuesday Wednesday Thursday Friday Saturday Sunday
Mon Tue Wed Thu Fri Sat Sun January February March April May June July August September October November December Jan Feb
Mar Apr Jun Jul Aug Sep Sept Oct Nov Dec Night Nights Day Days Shares Share Items Itemized Receipt Group House Even Evenly
Minus Without But Excluding No Yes Plus Each Per Card Cash USD EUR GBP CAD Trip People Who He She They Them His Her Their
Left Early Late Skipped Stayed Drove Separately Back Home To From On At In Of A An Or By Ways Way Half Third Rest Others
Other Also Too Again Same Duplicate Maybe Probably Kayak Ski Lift Boat Bar Pizza Wine Beer Merch Concert Show Museum
""".split()}
ME_WORDS = {"i", "me", "myself", "mine"}


class SplitError(ValueError):
    pass


# ---------- small helpers ----------

def to_cents(dec):
    return int((Decimal(dec) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def money(c, sym="$", signed=False):
    s = f"{sym}{abs(c) / 100:,.2f}"
    if signed:
        return ("+" if c > 0 else "-" if c < 0 else "") + s
    return ("-" + s) if c < 0 else s


def f2(c):
    return round(c / 100, 2)


def title(name):
    return name[:1].upper() + name[1:] if name else name


def split_names(s):
    parts = re.split(r"\s*(?:,|/|&|\band\b|;|\+)\s*", s.strip(), flags=re.I)
    return [title(p.strip(" .")) for p in parts if p.strip(" .")]


def find_amount(s):
    """Best money-looking number in s. Returns dict or None."""
    best = None
    for m in AMT.finditer(s):
        num = m.group("num")
        a, b = m.start("num"), m.end("num")
        before, after = s[max(0, a - 1):a], s[b:b + 12]
        sym = m.group("sym")
        code = m.group("code1") or m.group("code2")
        has_cur = bool(sym or code)
        if re.match(r"\s*%", after) or re.match(r"\s*[:/]\d", after) or re.search(r"\d[:/]$", s[max(0, a - 2):a]):
            continue
        if re.match(r"[A-Za-z]", before) and not has_cur:
            continue
        if not has_cur and "." not in num and re.match(r"\s*(?:nights?|days?|ppl|people|pm|am|x\b|tickets?|ways?|"
                                                       r"st|nd|rd|th|hrs?|hours?|mi|miles|km)", after, re.I):
            continue
        if not has_cur and "." not in num and re.search(r"[x×]\s*$", s[max(0, a - 2):a]):
            continue
        paren = bool(m.group("open") and m.group("close"))
        score = 3 * has_cur + 2 * paren + 2 * ("." in num) + ("," in num)
        if best is None or score > best["score"]:
            neg = bool(m.group("neg") or m.group("neg2") or paren)
            cur = code or (SYMBOLS.get(sym) if sym else None) or ("$" if sym == "$" else None)
            best = {"score": score, "cents": to_cents(num.replace(",", "")) * (-1 if neg else 1), "currency": cur,
                    "span": (m.start(), m.end()), "text": m.group(0).strip()}
    return best


def strip_prefix(line):
    line = BULLET.sub("", line, count=1)
    for _ in range(2):
        line = NUM_DATE.sub("", line, count=1)
        line = MONTH_DATE.sub("", line, count=1)
        line = DAY_DATE.sub("", line, count=1)
    return line.strip()


def leading_date(line):
    """The date written at the start of a line ('3/14', 'Mar 14:', 'Sat:'), or None. Kept for the ledger CSV only."""
    line = BULLET.sub("", line, count=1)
    for rx in (NUM_DATE, MONTH_DATE, DAY_DATE):
        m = rx.match(line)
        if m:
            return m.group(0).strip(" :,-\u2013")
    return None


def name_regex(names):
    if not names:
        return None
    alts = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return re.compile(rf"(?<![\w'])({alts})(?![\w'’])(?!['’]s\b)", re.I)


# ---------- the parser ----------

class Ctx:
    def __init__(self):
        self.trip = None
        self.people = []          # from the People line, in order
        self.people_given = False
        self.extra = []           # names found in expenses but not in the People line
        self.nights = {}
        self.nights_default = None
        self.currency = None
        self.rates = {}           # code -> Fraction (1 code = rate base)
        self.me = None
        self.flags = []
        self.assumptions = []

    @property
    def known(self):
        return self.people + [e for e in self.extra if e not in self.people]

    def canon(self, raw):
        if raw is None:
            return None
        low = re.sub(r"['’]s$", "", raw.strip().lower())
        for k in self.known:
            if k.lower() == low:
                return k
        return None

    def flag(self, kind, detail, lines=(), **extra):
        item = {"kind": kind, "detail": detail, "lines": list(lines)}
        item.update(extra)
        if item not in self.flags:
            self.flags.append(item)


def read_header(key, val, ctx):
    key = key.lower()
    if key in ("trip", "title", "name"):
        ctx.trip = val.strip() or ctx.trip
    elif key in ("people", "who", "group", "friends", "crew", "travelers", "travellers"):
        names = [n for n in split_names(re.sub(r"\(.*?\)", "", val)) if n]
        for n in names:
            if n.lower() not in [p.lower() for p in ctx.people]:
                ctx.people.append(n)
        ctx.people_given = bool(ctx.people)
    elif key in ("nights", "days"):
        val = re.sub(r"\(.*?\)", "", val)
        for m in re.finditer(rf"({NAME})\s*[:=]?\s*(\d+(?:\.\d+)?)", val):
            if m.group(1).lower() in ("all", "everyone", "others", "rest", "everybody"):
                ctx.nights_default = Fraction(m.group(2))
            else:
                ctx.nights[title(m.group(1))] = Fraction(m.group(2))
        lone = re.match(r"^\s*(\d+(?:\.\d+)?)\b", val)
        if lone:
            ctx.nights_default = Fraction(lone.group(1))
    elif key == "currency":
        v = val.strip().upper()
        code = SYMBOLS.get(v) or ("USD" if v == "$" else None) or next((c for c in CODES if c in v), None)
        if not code:
            raise SplitError(f"don't know the currency '{val.strip()}'. Use a code like USD, EUR, GBP, CAD")
        ctx.currency = code
    elif key in ("rate", "exchange rate", "fx"):
        m = re.search(r"1\s*([A-Z]{3}|[€$£¥₹])\s*=\s*(\d+(?:\.\d+)?)\s*([A-Z]{3}|[€$£¥₹])", val.upper())
        if not m:
            raise SplitError("couldn't read the rate. Write it like 'Rate: 1 EUR = 1.08 USD'")
        a, rate, b = m.group(1), m.group(2), m.group(3)
        conv = lambda x: SYMBOLS.get(x) or ("$" if x == "$" else x)
        ctx.rates[(conv(a), conv(b))] = Fraction(rate)
    elif key in ("me", "i am", "i'm"):
        ctx.me = title(val.strip().split()[0]) if val.strip() else None


def find_payer(rest, ctx, refund=False):
    """Return (payer_raw, span_to_remove) using explicit patterns only."""
    N = rf"(?P<n>{NAME})"
    pats = [rf"\bpaid\s+by\s+{N}", rf"\bpaid\s+for\s+by\s+{N}",
            rf"\bon\s+{N}['’]s\s+card\b", rf"\b{N}['’]s\s+card\b",
            rf"(?<![\w']){N}\s+(?:paid|covered|fronted|bought|got\s+it|put\s+it\s+on)\b(?!\s+by)",
            rf"^\s*{N}\s*:"]
    if refund:
        pats.insert(0, rf"\b(?:refund(?:ed)?|returned|back|credited)\b[^,]*?\b(?P<cut>to\s+{N})")
        pats.insert(1, rf"\b(?P<cut>to\s+{N})\b")
    bad = {"who", "already", "prepaid", "was", "is", "has", "had", "just", "and", "we", "they", "it", "all", "the",
           "each", "everyone", "been", "not", "half", "fully", "partly", "who's", "that", "this"}
    for p in pats:
        for m in re.finditer(p, rest, re.I):
            if m.group("n").lower() in bad:
                continue
            return m.group("n"), (m.span("cut") if "cut" in m.groupdict() and m.group("cut") else m.span())
    return None, None


def fallback_payer(rest, ctx):
    rx = name_regex(ctx.known)
    if not rx:
        return None, None
    for m in rx.finditer(rest):
        before = rest[:m.start()].lower().split()[-2:]
        if any(re.fullmatch(SPLIT_WORDS + r"[,:]?", w) or w in ("and", "&", ",") for w in before):
            return None, None
        return m.group(1), m.span()
    return None, None


def cap_candidates(clause):
    out = []
    for m in re.finditer(r"(?<![\w'])([A-Z][a-z]+)(?![\w'’])(?!['’]s\b)", clause):
        w = m.group(1)
        if w.lower() not in STOP and w not in out:
            out.append(w)
    return out


def parse_clause(clause, payer, base, ctx, lineno, learn):
    """Who shares this, and with what weights. base = the 'everyone' set. Returns dict."""
    raw_clause = clause
    clause = re.sub(r"\([^)]*\)", " ", clause)
    rx = name_regex(ctx.known)
    found = [ctx.canon(m.group(1)) for m in rx.finditer(clause)] if rx else []
    found = list(dict.fromkeys(f for f in found if f))
    unknown = [w for w in cap_candidates(clause) if not ctx.canon(w)]
    if unknown:
        learn.extend(u for u in unknown if u not in learn)
    res = {"mode": "equal", "participants": None, "weights": None, "said": raw_clause.strip(" ,;:-"), "default": False,
           "unknown": unknown}

    if NIGHTS_KW.search(clause):
        res["mode"] = "nights"
        if not found:
            res["participants"] = list(base)
            return res

    # percentages: "Leo 50% Sam 25% Mia 25%"
    pct = [(ctx.canon(n), Fraction(v)) for n, v in re.findall(rf"({NAME})\s*[:=]?\s*(\d+(?:\.\d+)?)\s*%", clause)]
    pct = [(n, v) for n, v in pct if n]
    if len(pct) >= 2:
        total = sum(v for _, v in pct)
        if total != 100:
            ctx.flag("percentages", f"line {lineno}: the percentages add up to {float(total):g}%, not 100%. I used them "
                     f"as proportions.", [lineno])
        res.update(mode="shares", participants=[n for n, _ in pct], weights={n: v for n, v in pct})
        return res
    # ratio: "2:1 Sam Leo" or "Sam/Leo 2:1"
    rm = re.search(r"(?<![\d.])(\d+(?:\.\d+)?(?:\s*:\s*\d+(?:\.\d+)?)+)(?![\d.])", clause)
    if rm:
        nums = [Fraction(x) for x in re.split(r"\s*:\s*", rm.group(1))]
        if len(nums) == len(found):
            res.update(mode="shares", participants=found, weights=dict(zip(found, nums)))
            return res
        ctx.flag("ratio", f"line {lineno}: the ratio {rm.group(1)} has {len(nums)} parts but I found {len(found)} names. "
                 f"I split it evenly instead; say who gets which part.", [lineno])
    # explicit shares: "shares Leo 2 Sam 1" / "Leo x2"
    pairs = re.findall(rf"({NAME})\s*[x×]\s*(\d+(?:\.\d+)?)\b", clause, re.I)
    if re.search(r"\b(?:shares?|weights?|parts?|portions?)\b", clause, re.I):
        pairs += re.findall(rf"({NAME})\s*[:=]?\s*(\d+(?:\.\d+)?)\b", clause)
    pairs = [(ctx.canon(n), Fraction(v)) for n, v in pairs if ctx.canon(n)]
    multipliers = dict(pairs)

    excluded = []
    for m in re.finditer(rf"\b(?:not|except|minus|without|but|excluding|exclude|excl\.?|no|everyone but)\s+"
                         rf"((?:{NAME})(?:\s*(?:,|and|&|or|/|nor)\s*(?:{NAME}))*)", clause, re.I):
        for n in split_names(re.sub(r"\b(?:or|nor)\b", ",", m.group(1))):
            c = ctx.canon(n)
            if c:
                excluded.append(c)
    for m in re.finditer(rf"({NAME})\s+(?:skipped|didn['’]?t|did not|wasn['’]?t|was not|sat out|bailed|isn['’]?t|"
                         rf"left before|missed)", clause, re.I):
        c = ctx.canon(m.group(1))
        if c:
            excluded.append(c)
    excluded = list(dict.fromkeys(excluded))
    included = [n for n in found if n not in excluded]

    if pairs and not excluded and set(multipliers) == set(found) and re.search(r"\bshares?\b", clause, re.I):
        parts = list(multipliers)
    elif excluded:
        parts = [p for p in base if p not in excluded] + [n for n in included if n not in base]
    elif EVERYONE.search(clause):
        parts = list(base) + [n for n in included if n not in base]
    elif included:
        parts = list(included)
        if re.search(r"\bwith\b", clause, re.I) and not re.search(r"\b(?:between|among|just|only)\b", clause, re.I):
            if payer and payer not in parts:
                parts.insert(0, payer)
    else:
        parts = list(base)
        res["default"] = True
    order = {p: i for i, p in enumerate(ctx.known)}
    parts = sorted(dict.fromkeys(parts), key=lambda p: order.get(p, 999))
    res["participants"] = parts
    if multipliers:
        res["mode"] = "shares"
        res["weights"] = {p: multipliers.get(p, Fraction(1)) for p in parts}
    return res


class Splitter:
    def __init__(self, ctx):
        self.ctx = ctx
        self.rr = 0

    def allocate(self, cents, weights, payer):
        """Split signed cents by weights (dict person->Fraction), whole cents, deterministic remainder rule."""
        people = [p for p in self.ctx.known if p in weights] + [p for p in weights if p not in self.ctx.known]
        W = sum(weights[p] for p in people)
        if W <= 0:
            raise SplitError("a split has no one in it")
        sign, A = (-1 if cents < 0 else 1), abs(cents)
        out = {p: int((A * weights[p]) // W) for p in people}
        left = A - sum(out.values())
        roster = self.ctx.known
        owers = [p for p in people if p != payer and weights[p] > 0] or [p for p in people if weights[p] > 0]
        while left > 0:
            for k in range(len(roster)):
                idx = (self.rr + k) % len(roster)
                if roster[idx] in owers:
                    out[roster[idx]] += 1
                    self.rr = idx + 1
                    left -= 1
                    break
            else:  # owers not on roster (shouldn't happen)
                out[owers[0]] += left
                left = 0
        return {p: sign * v for p, v in out.items()}


def detect_table(lines):
    rows = [l for l in lines if l.strip()]

    def cells_of(l, sep):
        if sep == "|":
            return [c.strip() for c in l.strip().strip("|").split("|")]
        return [c.strip() for c in next(csv.reader([l], delimiter=sep, skipinitialspace=True))]

    for sep in ("|", "\t", ","):
        cand = [l for l in rows if l.count(sep) >= (2 if sep == "|" else 1) and not HEADER.match(l)]
        for h in range(min(4, len(cand))):
            cells = [c.lower() for c in cells_of(cand[h], sep)]
            if len(cells) < 3 or any(re.search(r"\d", c) or len(c.split()) > 3 for c in cells):
                continue
            if not (any(re.search(r"amount|cost|price|total|\$|spent", c) for c in cells) and
                    any(re.search(r"paid|payer|who", c) for c in cells)):
                continue
            rest = cand[h + 1:]
            body = [l for l in rest if not re.match(r"^\s*\|?\s*:?-{2,}", l)]
            ok = [l for l in body if abs(len(cells_of(l, sep)) - len(cells)) <= (1 if sep == "|" else 0)]
            if len(ok) >= max(1, len(body) * 0.6):
                return sep, cells, [cand[h]] + [l for l in rest if l in ok or re.match(r"^\s*\|?\s*:?-{2,}", l)]
    return None


def table_rows(sep, cells, cand):
    col = {}
    for i, c in enumerate(cells):
        if "payer" in c or "paid" in c or c in ("by", "who paid"):
            col.setdefault("payer", i)
        elif re.search(r"split|between|shared|among|participants|for whom|who|people|with", c):
            col.setdefault("split", i)
        elif re.search(r"amount|cost|price|total|\$|spent", c):
            col.setdefault("amount", i)
        elif re.search(r"date|day|when", c):
            col.setdefault("date", i)
        elif re.search(r"what|item|expense|desc|for|thing|memo|note|name", c):
            col.setdefault("desc", i)
    out = []
    for raw in cand[1:]:
        if re.match(r"^\s*\|?\s*:?-{2,}", raw):
            continue
        cs = [c.strip() for c in (raw.strip().strip("|").split("|") if sep == "|" else
                                  next(csv.reader([raw], delimiter=sep, skipinitialspace=True)))]
        get = lambda k: cs[col[k]] if k in col and col[k] < len(cs) else ""
        out.append((raw, {"desc": get("desc"), "amount": get("amount"), "payer": get("payer"), "split": get("split"),
                          "date": get("date")}))
    return out


def parse(text):
    if not text or not text.strip():
        raise SplitError("there's nothing to split. Paste the expenses, one per line, like 'Dinner $84 paid by Sam, everyone'")
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    ctx = Ctx()
    for l in lines:
        m = HEADER.match(l)
        if m:
            read_header(m.group(1), m.group(2), ctx)
    table = detect_table(lines)
    table_raw = set(table[2]) if table else set()
    if table:
        seen_rows = table_rows(*table)
    # pass 1 learns names when there is no People line; pass 2 does the real parse
    passes = 1 if ctx.people_given else 2
    trip_line = None
    for p in range(passes):
        learned = []
        ctx.flags, ctx.assumptions = [], []
        entries = []
        i = 0
        first_content = True
        while i < len(lines):
            raw = lines[i]
            lineno = i + 1
            if not raw.strip() or raw.strip().startswith("#") or HEADER.match(raw):
                i += 1
                continue
            if raw in table_raw:
                if table and raw == table[2][0]:
                    for r, fields in seen_rows:
                        entries.append(("row", lines.index(r) + 1, r, fields, None))
                i += 1
                continue
            body = strip_prefix(raw)
            is_item_header = bool(re.search(r"\b(?:itemi[sz]ed|items|receipt)\b\s*:?\s*$", body, re.I)) or \
                (body.endswith(":") and not find_amount(body))
            if is_item_header:
                items, j = [], i + 1
                while j < len(lines) and lines[j].strip() and \
                        (re.match(r"^\s{2,}\S|^\t", lines[j]) or BULLET.match(lines[j])) and not HEADER.match(lines[j]):
                    items.append((j + 1, lines[j]))
                    j += 1
                if items:
                    entries.append(("receipt", lineno, raw, None, items))
                    i = j
                    first_content = False
                    continue
            if lineno == trip_line or (first_content and not find_amount(body) and not UNREADABLE.search(body)
                                       and ctx.trip is None and len(body.split()) <= 6
                                       and not re.search(r"\bpaid\b", body, re.I)):
                ctx.trip = ctx.trip or re.sub(r"\s*\([^)]*\)", "", body).strip(" :") or body.strip(" :")
                trip_line = lineno
                first_content = False
                i += 1
                continue
            first_content = False
            entries.append(("line", lineno, raw, None, None))
            i += 1
        expenses = []
        for kind, lineno, raw, fields, items in entries:
            e = parse_entry(kind, lineno, raw, fields, items, ctx, learned)
            if e:
                expenses.append(e)
        if p == 0 and passes == 2:
            for n in learned:
                if n.lower() not in [k.lower() for k in ctx.people]:
                    ctx.people.append(n)
    if not ctx.known:
        raise SplitError("couldn't find anyone's name. Add a line like 'People: Sam, Jess, Leo' and say who paid each "
                         "expense ('paid by Sam')")
    return ctx, expenses


def parse_entry(kind, lineno, raw, fields, items, ctx, learned):
    """Turn one line/row/receipt into an expense dict (amounts in cents, unresolved)."""
    if kind == "row":
        body = " ".join(x for x in [fields["desc"], fields["amount"]] if x)
        amt = find_amount(fields["amount"]) if fields["amount"] else None
        unreadable = amt is None and bool(UNREADABLE.search(fields["amount"] or "[?]"))
        if amt is None and not unreadable:
            if re.search(r"\btotal\b", fields["desc"], re.I):
                return None
            ctx.flag("ignored line", f"line {lineno}: no amount, so I skipped it: {raw.strip()}", [lineno])
            return None
        if re.search(r"^\s*(?:grand\s+)?(?:sub)?totals?\b", fields["desc"], re.I):
            return {"kind": "stated_total", "line": lineno, "cents": amt["cents"] if amt else None}
        payer_raw = fields["payer"] or None
        desc = fields["desc"] or f"Expense on line {lineno}"
        clause = fields["split"]
        refund = bool(amt and amt["cents"] < 0) or bool(re.search(r"\brefund", desc, re.I))
        if payer_raw and payer_raw.lower() in ME_WORDS:
            payer_raw = payer_raw.lower()
        return finish_expense(lineno, raw, desc, amt, unreadable, payer_raw, clause, refund, ctx, learned,
                              date=fields.get("date") or None)

    body = strip_prefix(raw)
    notes = []
    for m in re.finditer(r"\(([^)]*)\)", body):
        if not re.fullmatch(r"\s*[-−]?[$€£¥₹]?\s*[\d.,]+\s*(?:[A-Z]{3})?\s*", m.group(1)):
            notes.append(m.group(1).strip())
    if kind == "receipt":
        hdr = re.sub(r"\b(?:itemi[sz]ed|items|receipt)\b\s*:?\s*$", "", body, flags=re.I).rstrip(" :,-")
        amt = find_amount(re.sub(r"\([^)]*\)", " ", hdr))
        rest = hdr
        if amt:
            rest = hdr.replace(amt["text"], " ", 1)
        payer_raw, span = find_payer(rest, ctx)
        if not payer_raw:
            payer_raw, span = fallback_payer(rest, ctx)
        rest2 = (rest[:span[0]] + " " + rest[span[1]:]) if span else rest
        desc, clause = split_desc(rest2, ctx)
        e = finish_expense(lineno, raw, desc or f"Receipt on line {lineno}", None, False, payer_raw, clause, False, ctx,
                           learned, date=leading_date(raw))
        e["method"] = "itemized"
        e["stated_total"] = amt["cents"] if amt else None
        e["stated_currency"] = amt["currency"] if amt else None
        e["items"] = []
        for ilineno, iraw in items:
            ib = strip_prefix(iraw)
            iamt = find_amount(re.sub(r"\((?![\s\d.,$€£¥-]*\))[^)]*\)", " ", ib))
            if SUBTOTAL_LINE.match(ib):  # the receipt's printed subtotal: a check on the items, not an item
                if iamt:
                    e["stated_subtotal"] = iamt
                    e["stated_subtotal_line"] = ilineno
                continue
            if TOTAL_LINE.match(ib):  # a printed total inside the receipt: same as the amount on the payer line
                if iamt and e["stated_total"] is None:
                    e["stated_total"] = iamt["cents"]
                    e["stated_currency"] = iamt["currency"]
                continue
            pctm = re.search(r"(\d+(?:\.\d+)?)\s*%", ib)
            iun = iamt is None and bool(UNREADABLE.search(ib))
            irest = ib.replace(iamt["text"], " ", 1) if iamt else UNREADABLE.sub(" ", ib)
            if pctm and not iamt:
                irest = irest.replace(pctm.group(0), " ")
            idesc, iclause = split_desc(irest, ctx)
            e["items"].append({"line": ilineno, "text": iraw.strip(), "description": idesc or ib.strip(),
                               "amt": iamt, "unreadable": iun, "pct": Fraction(pctm.group(1)) if pctm and not iamt else None,
                               "clause": iclause, "proportional": bool(PROPORTIONAL.match(idesc or ib)) and
                               not (name_regex(ctx.known) and name_regex(ctx.known).search(iclause))})
        return e

    clean_body = re.sub(r"\((?![\s\d.,$€£¥₹-]*\))[^)]*\)", " ", body)
    amt = find_amount(clean_body)
    if amt:  # keep a short label in brackets that sits before the amount, like "Cabin (Airbnb) $642"
        pos = body.find(amt["text"])
        keep = lambda m: m.group(0) if (pos < 0 or m.end() <= pos) and len(m.group(1).split()) <= 3 \
            and not re.search(r"\d", m.group(1)) and not (name_regex(ctx.known) and name_regex(ctx.known).search(m.group(1))) \
            else " "
        clean_body = re.sub(r"\((?![\s\d.,$€£¥₹-]*\))([^)]*)\)", keep, body)
        notes = [n for n in notes if f"({n})" not in clean_body]
    unreadable = bool(UNREADABLE.search(clean_body)) and (amt is None or amt["score"] < 2)
    if unreadable:
        amt = None
    if amt is None and not unreadable:
        ctx.flag("ignored line", f"line {lineno}: no amount, so I skipped it: {raw.strip()}", [lineno])
        return None
    if amt and re.match(r"^\s*(?:grand\s+)?(?:sub)?totals?\b", clean_body, re.I):
        return {"kind": "stated_total", "line": lineno, "cents": amt["cents"]}
    rest = clean_body.replace(amt["text"], " ", 1) if amt else UNREADABLE.sub(" ", clean_body, count=1)
    refund = bool(amt and amt["cents"] < 0) or bool(re.search(r"\b(?:refund|refunded|returned|credit)\b", rest, re.I))
    if amt and refund and amt["cents"] > 0:
        amt = dict(amt, cents=-amt["cents"])
    payer_raw, span = find_payer(rest, ctx, refund)
    if not payer_raw:
        payer_raw, span = fallback_payer(rest, ctx)
    rest2 = (rest[:span[0]] + " " + rest[span[1]:]) if span else rest
    desc, clause = split_desc(rest2, ctx)
    e = finish_expense(lineno, raw, desc or f"Expense on line {lineno}", amt, unreadable, payer_raw, clause, refund, ctx,
                       learned, date=leading_date(raw))
    if notes:
        e["notes"] = notes
    return e


def split_desc(rest, ctx):
    rest = re.sub(r"\s+", " ", rest).strip(" ,;:-–")
    rest = re.sub(r"^(?:for|on)\s+(?:the\s+)?", "", rest, flags=re.I)
    cuts = [len(rest)]
    for p in [r",", r";", r"\s[-–]\s", r":", r"\bpaid\b", rf"\b{SPLIT_WORDS}\b(?!['’])", r"\bby nights?\b",
              r"\b(?:everyone|everybody|all of us|evenly)\b", r"\bto\s+[A-Z]", r"\b(?:refund(?:ed)?\s+)?to\b(?=\s+\w+\s*$)"]:
        m = re.search(p, rest, re.I if p != r"\bto\s+[A-Z]" else 0)
        if m and m.start() > 0:
            cuts.append(m.start())
        elif m and m.start() == 0 and p not in (r",", r";", r":"):
            cuts.append(0)
    rx = name_regex(ctx.known)
    if rx:
        m = rx.search(rest)
        if m:
            cuts.append(m.start())
    cut = min(cuts)
    desc = rest[:cut].strip(" ,;:-–")
    clause = rest[cut:].strip(" ,;:-–")
    desc = re.sub(r"\s+(?:for|at|on|from)$", "", desc, flags=re.I)
    return desc, clause


def finish_expense(lineno, raw, desc, amt, unreadable, payer_raw, clause, refund, ctx, learned, date=None):
    e = {"kind": "expense", "line": lineno, "text": raw.strip(), "description": desc.strip(), "amt": amt,
         "unreadable": unreadable, "payer_raw": payer_raw, "clause": clause or "", "refund": refund, "date": date}
    if payer_raw and payer_raw.lower() not in ME_WORDS and not ctx.canon(payer_raw):
        if title(payer_raw) not in learned:
            learned.append(title(payer_raw))
    for u in cap_candidates(re.sub(r"\([^)]*\)", " ", clause or "")):
        if not ctx.canon(u) and u not in learned:
            learned.append(u)
    return e


# ---------- resolving and the math ----------

def build(text):
    ctx, raw_exp = parse(text)
    base_code = ctx.currency
    seen_cur = Counter()
    for e in raw_exp:
        amts = [e.get("amt")] + [it.get("amt") for it in e.get("items", [])]
        for a in amts:
            if a and a.get("currency"):
                seen_cur[a["currency"]] += 1
    def code_of(c):
        if c == "$":
            return base_code if base_code in DOLLAR_CODES else "USD"
        return c
    codes = Counter()
    for c, n in seen_cur.items():
        codes[code_of(c)] += n
    if not base_code:
        base_code = codes.most_common(1)[0][0] if codes else None
    others = [c for c in codes if c != base_code]
    missing = [c for c in others if (c, base_code) not in ctx.rates and (base_code, c) not in ctx.rates]
    if missing:
        listing = ", ".join(f"{c} on {codes[c]} line{'s' if codes[c] > 1 else ''}" for c in [base_code] + others)
        raise SplitError(f"two currencies here ({listing}). Tell me the exchange rate you actually used, like "
                         f"'Rate: 1 {missing[0]} = <rate> {base_code}'. I won't guess one.")
    sym = SHOW_SYMBOL.get(base_code, "$" if base_code is None else base_code + " ")
    conversions = []

    def convert(a, lineno):
        if not a:
            return None
        c = code_of(a["currency"]) if a.get("currency") else base_code
        if c == base_code or c is None:
            return a["cents"]
        if (c, base_code) in ctx.rates:
            r = ctx.rates[(c, base_code)]
        else:
            r = 1 / ctx.rates[(base_code, c)]
        out = int((Decimal(a["cents"]) * Decimal(r.numerator) / Decimal(r.denominator)).quantize(Decimal("1"), ROUND_HALF_UP))
        conversions.append({"line": lineno, "from": f2(a["cents"]), "from_currency": c, "to": f2(out),
                            "rate": float(r)})
        return out

    people = ctx.known
    order = {p: i for i, p in enumerate(people)}
    sp = Splitter(ctx)
    expenses, default_lines, lodging_lines, stated_totals = [], [], [], []
    everyone = list(ctx.people) if ctx.people_given else list(people)
    if not ctx.people_given:
        ctx.assumptions.append(f"No People line, so I used the {len(people)} names I found: {', '.join(people)}.")
    for e in raw_exp:
        if e.get("kind") == "stated_total":
            stated_totals.append(e)
            continue
        lineno = e["line"]
        out = {"id": len(expenses) + 1, "line": lineno, "text": e["text"], "description": e["description"],
               "amount": None, "payer": None, "method": e.get("method", "equal"), "split_said": e["clause"],
               "participants": [], "shares": {}, "status": "counted"}
        if e.get("notes"):
            out["notes"] = e["notes"]
        if e.get("date"):
            out["date"] = e["date"]
        # payer
        pr = e["payer_raw"]
        payer = None
        if pr and pr.lower() in ME_WORDS:
            if ctx.me:
                payer = ctx.canon(ctx.me) or ctx.me
            else:
                out["status"] = "needs_info"
                ctx.flag("who is me", f"line {lineno}: '{pr}' paid, but I don't know whose name that is. Add 'Me: "
                         f"<your name>' or put the name in.", [lineno])
        elif pr:
            payer = ctx.canon(pr) or title(pr)
            if payer not in people:
                ctx.extra.append(payer)
                people = ctx.known
        elif out["status"] == "counted":
            out["status"] = "needs_info"
            ctx.flag("no payer", f"line {lineno}: I couldn't tell who paid for '{e['description']}'. Say 'paid by <name>'.",
                     [lineno], description=e["description"])
        out["payer"] = payer
        if ctx.people_given and payer and payer not in ctx.people:
            ctx.flag("not in people list", f"{payer} paid for '{e['description']}' (line {lineno}) but isn't on the "
                     f"People line. I counted what {payer} paid but left {payer} out of 'everyone' splits.", [lineno],
                     name=payer)
        res = parse_clause(e["clause"], payer, everyone, ctx, lineno, [])
        for u in res["unknown"]:
            if ctx.people_given and not ctx.canon(u):
                ctx.flag("not in people list", f"'{u}' shows up on line {lineno} but isn't on the People line, so I "
                         f"left them out of that split. Add them to People if they were part of it.", [lineno], name=u)
        if res["default"] and e.get("method") != "itemized" and not e["unreadable"] and out["status"] == "counted":
            default_lines.append(lineno)
        mode = res["mode"]
        if mode == "equal" and res["default"] and (ctx.nights or ctx.nights_default) and LODGING.search(e["description"]):
            mode = "nights"
            lodging_lines.append(lineno)
        parts = res["participants"]
        if not parts:
            out["status"] = "needs_info"
            ctx.flag("no one shares it", f"line {lineno}: after the exclusions nobody is left to split '{e['description']}'.",
                     [lineno])
        weights = res["weights"] or {p: Fraction(1) for p in parts}
        if mode == "nights":
            out["method"] = "nights"
            miss = [p for p in parts if p not in ctx.nights and ctx.nights_default is None]
            if miss:
                out["status"] = "needs_info"
                ctx.flag("missing nights", f"line {lineno}: '{e['description']}' is split by nights, but I don't have "
                         f"nights for {', '.join(miss)}. Add them to the Nights line.", [lineno])
            else:
                weights = {p: ctx.nights.get(p, ctx.nights_default) for p in parts}
                out["nights"] = {p: float(w) for p, w in weights.items()}
                if sum(weights.values()) == 0:
                    out["status"] = "needs_info"
        elif mode == "shares":
            out["method"] = "shares"
            out["weights"] = {p: float(w) for p, w in weights.items()}
        out["participants"] = parts

        if e.get("method") == "itemized":
            out["method"] = "itemized"
            itemize(e, out, parts, weights if mode != "nights" else {p: Fraction(1) for p in parts}, payer, ctx, sp,
                    convert, everyone, sym)
        else:
            if e["unreadable"]:
                out["status"] = "unreadable"
                ctx.flag("unreadable", f"line {lineno}: the amount for '{e['description']}' is unreadable ([?]). It's "
                         f"not in the balances until you tell me the number.", [lineno], description=e["description"])
            else:
                cents = convert(e["amt"], lineno)
                out["amount_cents"] = cents
                if e["amt"] and code_of(e["amt"].get("currency") or base_code) != base_code and base_code:
                    out["original"] = {"amount": f2(e["amt"]["cents"]), "currency": code_of(e["amt"]["currency"])}
                if cents == 0:
                    out["status"] = "needs_info"
                if out["status"] == "counted":
                    out["shares_cents"] = sp.allocate(cents, weights, payer)
        if e["refund"] and out.get("amount_cents", 0) < 0:
            out["refund"] = True
        expenses.append(out)

    if default_lines:
        ctx.assumptions.append(f"No split given on line{'s' if len(default_lines) > 1 else ''} "
                               f"{', '.join(map(str, default_lines))}, so I split "
                               f"{'those' if len(default_lines) > 1 else 'it'} with everyone.")
    if lodging_lines:
        ctx.assumptions.append(f"Line{'s' if len(lodging_lines) > 1 else ''} {', '.join(map(str, lodging_lines))} "
                               f"look{'' if len(lodging_lines) > 1 else 's'} like lodging, so I split by nights stayed.")
    for c in conversions:
        ctx.assumptions.append(f"Line {c['line']}: {c['from']:,.2f} {c['from_currency']} = {c['to']:,.2f} {base_code} at "
                               f"your rate of {c['rate']:g}.")

    people = ctx.known
    paid = {p: 0 for p in people}
    owed = {p: 0 for p in people}
    for x in expenses:
        if x["status"] != "counted":
            continue
        paid[x["payer"]] = paid.get(x["payer"], 0) + x["amount_cents"]
        for p, c in x["shares_cents"].items():
            owed[p] = owed.get(p, 0) + c
    people = [p for p in ctx.known if p in paid or p in owed]
    net = {p: paid.get(p, 0) - owed.get(p, 0) for p in people}
    if sum(net.values()) != 0:
        raise SplitError("internal check failed: balances don't net to zero")
    total = sum(x["amount_cents"] for x in expenses if x["status"] == "counted")
    transfers, method = settle(net, people)
    find_duplicates(expenses, ctx, sym)
    for s in stated_totals:
        if s["cents"] is not None and s["cents"] != total:
            ctx.flag("stated total", f"line {s['line']} says the total is {money(s['cents'], sym)}; the counted expenses add up "
                     f"to {money(total, sym)}.", [s["line"]], stated=f2(s["cents"]))

    trip = ctx.trip or "Trip"
    for t in transfers:
        fors = []
        for x in sorted([x for x in expenses if x["status"] == "counted" and x["payer"] == t["to_name"]
                         and x["shares_cents"].get(t["from_name"], 0) > 0],
                        key=lambda x: (-x["shares_cents"][t["from_name"]], x["id"])):
            d = short(x["description"])
            if d.lower() not in [f.lower() for f in fors]:
                fors.append(d)
        t["for"] = fors
        if fors:
            shown = fors[:3]
            note = f"{trip}: {', '.join(shown)}" + (f" + {len(fors) - 3} more" if len(fors) > 3 else "")
        else:
            note = f"{trip}: settling up"
        t["note"] = note[:90]

    shares = {p: owed.get(p, 0) for p in people}
    in_spend = [p for p in people if shares[p] > 0] or people
    lo = min(in_spend, key=lambda p: (shares[p], order.get(p, 0)))
    hi = max(in_spend, key=lambda p: (shares[p], -order.get(p, 0)))
    ledger = {
        "trip": trip,
        "currency": base_code,
        "symbol": sym.strip() if base_code else "$",
        "people": people,
        "people_given": ctx.people_given,
        "nights": {p: float(v) for p, v in ctx.nights.items()} or None,
        "expense_count": len(expenses),
        "counted_count": sum(1 for x in expenses if x["status"] == "counted"),
        "total": f2(total),
        "average_share": f2(round(total / len(in_spend))) if in_spend else 0.0,
        "spend_range": {"min": {"name": lo, "share": f2(shares[lo])}, "max": {"name": hi, "share": f2(shares[hi])}},
        "per_person": [{"name": p, "paid": f2(paid.get(p, 0)), "share": f2(owed.get(p, 0)), "net": f2(net[p])}
                       for p in people],
        "transfers": [{"from": t["from_name"], "to": t["to_name"], "amount": f2(t["cents"]), "for": t["for"],
                       "note": t["note"]} for t in transfers],
        "transfer_method": method,
        "expenses": [public_expense(x) for x in expenses],
        "flags": ctx.flags,
        "assumptions": ctx.assumptions,
        "conversions": conversions,
        "rates": [{"from": a, "to": b, "rate": float(r)} for (a, b), r in ctx.rates.items()],
        "rounding_rule": ROUNDING_RULE,
    }
    return ledger


def short(desc):
    d = re.sub(r"\s+", " ", desc).strip()
    return d if len(d) <= 26 else d[:24].rsplit(" ", 1)[0]


def infer_from_subtotal(e, out, ctx, convert, sym):
    """One smudged item + a printed subtotal -> the missing price is subtotal minus the readable items. Only when exactly
    one regular item is unreadable and the result is positive; two or more missing are reported, never guessed.
    Returns {item line: cents} for the inferred item (or {})."""
    sub_amt = e.get("stated_subtotal")
    if not sub_amt:
        return {}
    lineno = out["line"]
    subtotal = convert(sub_amt, e.get("stated_subtotal_line", lineno))
    out["stated_subtotal"] = f2(subtotal)
    regular = [it for it in e["items"] if not it["proportional"] and it["pct"] is None]
    missing = [it for it in regular if it["unreadable"] or it["amt"] is None]
    readable = sum(convert(it["amt"], it["line"]) for it in regular if it["amt"] is not None and not it["unreadable"])
    if len(missing) == 1:
        guess = subtotal - readable
        it = missing[0]
        if guess > 0:
            out["inferred_from_subtotal"] = {"line": it["line"], "description": it["description"], "amount": f2(guess),
                                             "subtotal": f2(subtotal), "readable_items": f2(readable)}
            ctx.flag("inferred from subtotal", f"receipt on line {lineno}: '{it['description']}' (line {it['line']}) was "
                     f"unreadable, so I worked it out from the printed subtotal: {money(subtotal, sym)} - "
                     f"{money(readable, sym)} for the readable items = {money(guess, sym)}. It's counted; check it "
                     f"against the receipt.", [lineno, it["line"]], description=it["description"], amount=f2(guess),
                     subtotal=f2(subtotal))
            return {it["line"]: guess}
        ctx.flag("receipt subtotal", f"receipt on line {lineno}: the printed subtotal is {money(subtotal, sym)} but the "
                 f"readable items already add up to {money(readable, sym)}, so it can't be the missing "
                 f"'{it['description']}' price. Check the subtotal and that line.", [lineno, it["line"]],
                 stated=f2(subtotal), items_total=f2(readable))
    elif len(missing) >= 2:
        ctx.flag("receipt subtotal", f"receipt on line {lineno}: {len(missing)} items are unreadable, so the printed "
                 f"subtotal ({money(subtotal, sym)}) can't tell me each price. I didn't guess; tell me the numbers.",
                 [lineno] + [it["line"] for it in missing], stated=f2(subtotal), items_total=f2(readable))
    elif readable != subtotal:
        ctx.flag("receipt subtotal", f"receipt on line {lineno}: the printed subtotal is {money(subtotal, sym)} but the "
                 f"items add up to {money(readable, sym)}. I used the items; check for a missing or mistyped line.",
                 [lineno], stated=f2(subtotal), items_total=f2(readable))
    return {}


def itemize(e, out, parts, weights, payer, ctx, sp, convert, everyone, sym):
    lineno = out["line"]
    items_out, per, prop = [], {}, []
    regular_total = 0
    unreadable = []
    inferred = infer_from_subtotal(e, out, ctx, convert, sym)
    for it in e["items"]:
        row = {"line": it["line"], "description": it["description"], "amount": None, "split_said": it["clause"],
               "participants": [], "shares": {}}
        if it["line"] in inferred:
            row["inferred_from_subtotal"] = True
        elif it["unreadable"]:
            unreadable.append(it)
            row["status"] = "unreadable"
            items_out.append(row)
            continue
        if it["pct"] is not None and it["proportional"]:
            row["percent"] = float(it["pct"])
            prop.append((it, row))
            items_out.append(row)
            continue
        if it["amt"] is None and it["line"] not in inferred:
            row["status"] = "no amount"
            items_out.append(row)
            continue
        cents = inferred[it["line"]] if it["line"] in inferred else convert(it["amt"], it["line"])
        row["amount"] = f2(cents)
        if it["proportional"]:
            row["cents"] = cents
            prop.append((it, row))
            items_out.append(row)
            continue
        res = parse_clause(it["clause"], payer, parts, ctx, it["line"], [])
        ip = res["participants"]
        if not ip:
            row["status"] = "no one shares it"
            items_out.append(row)
            continue
        w = res["weights"] or ({p: weights.get(p, Fraction(1)) for p in ip} if res["default"] else {p: Fraction(1) for p in ip})
        sh = sp.allocate(cents, w, payer)
        row["participants"] = ip
        row["shares"] = {p: f2(c) for p, c in sh.items()}
        for p, c in sh.items():
            per[p] = per.get(p, 0) + c
        regular_total += cents
        items_out.append(row)
    prop_total = 0
    for it, row in prop:
        if "percent" in row:
            c = int((Decimal(regular_total) * Decimal(str(row["percent"])) / 100).quantize(Decimal("1"), ROUND_HALF_UP))
            row["amount"] = f2(c)
            row["computed"] = f"{row['percent']:g}% of {money(regular_total, sym)}"
            row["cents"] = c
        prop_total += row["cents"]
    if prop_total and any(v > 0 for v in per.values()):
        w = {p: Fraction(v) for p, v in per.items() if v > 0}
        sh = sp.allocate(prop_total, w, payer)
        for p, c in sh.items():
            per[p] = per.get(p, 0) + c
        names = ", ".join(r["description"] for _, r in prop)
        ctx.assumptions.append(f"Line {lineno} receipt: {names} split in proportion to what each person's items cost.")
        for _, row in prop:
            row["split_said"] = "in proportion to items"
            row["participants"] = list(w)
    for _, row in prop:
        row.pop("cents", None)
    total = regular_total + prop_total
    out["items"] = items_out
    out["items_total"] = f2(total)
    if e.get("stated_total") is not None:
        out["stated_total"] = f2(e["stated_total"])
    if unreadable:
        names = ", ".join(f"'{u['description']}' (line {u['line']})" for u in unreadable)
        hint = None
        has_pct = any("percent" in r for _, r in prop)
        if e.get("stated_total") is not None and len(unreadable) == 1 and not has_pct:
            hint = e["stated_total"] - total
            if hint > 0:
                out["missing_line_if_total_right"] = f2(hint)
            else:
                hint = None
        out["unreadable_items"] = [u["line"] for u in unreadable]
        ctx.flag("unreadable", f"receipt on line {lineno}: {names} is unreadable ([?]), so it's not in the balances. "
                 f"Everything else on the receipt is counted" +
                 (", and the tax/tip split will shift a little once it's added" if prop else "") + "." +
                 (f" If the receipt total of {money(e['stated_total'], sym)} is right, that line is {money(hint, sym)}; "
                  f"confirm it and I'll add it." if hint is not None else " Tell me the number and I'll redo it."),
                 [lineno] + [u["line"] for u in unreadable], description=unreadable[0]["description"],
                 **({"if_total_right": f2(hint)} if hint is not None else {}))
    if out["status"] != "counted":
        return
    if not per:
        out["status"] = "needs_info"
        return
    if e.get("stated_total") is not None and e["stated_total"] != total and not unreadable:
        ctx.flag("receipt total", f"receipt on line {lineno}: it says {money(e['stated_total'], sym)} but the items add up "
                 f"to {money(total, sym)}. I used the items; check for a missing or mistyped line.", [lineno],
                 stated=f2(e["stated_total"]), items_total=f2(total))
    out["amount_cents"] = total
    out["shares_cents"] = per
    out["participants"] = [p for p in ctx.known if p in per]


def public_expense(x):
    y = {k: v for k, v in x.items() if k not in ("amount_cents", "shares_cents")}
    y["amount"] = f2(x["amount_cents"]) if x.get("amount_cents") is not None and x["status"] == "counted" else \
        (f2(x["amount_cents"]) if x.get("amount_cents") is not None else None)
    y["shares"] = {p: f2(c) for p, c in x.get("shares_cents", {}).items()}
    return y


def find_duplicates(expenses, ctx, sym):
    xs = [x for x in expenses if x.get("amount_cents") is not None]
    for i, a in enumerate(xs):
        for b in xs[i + 1:]:
            if a["amount_cents"] != b["amount_cents"] or a["payer"] != b["payer"]:
                continue
            da, db = a["description"].lower(), b["description"].lower()
            sim = SequenceMatcher(None, da, db).ratio()
            if sim >= 0.6 or da in db or db in da:
                ctx.flag("possible duplicate", f"lines {a['line']} and {b['line']}: '{a['description']}' and "
                         f"'{b['description']}', both {money(a['amount_cents'], sym)} paid by {a['payer']}. Both are "
                         f"counted. If it's the same charge, tell me and I'll take one out.", [a["line"], b["line"]],
                         description=a["description"], amount=f2(a["amount_cents"]))


def greedy(group, nets, order):
    bal = {p: nets[p] for p in group}
    out = []
    while True:
        debt = [p for p in bal if bal[p] < 0]
        cred = [p for p in bal if bal[p] > 0]
        if not debt or not cred:
            break
        d = min(debt, key=lambda p: (bal[p], order[p]))
        c = max(cred, key=lambda p: (bal[p], -order[p]))
        amt = min(-bal[d], bal[c])
        out.append({"from_name": d, "to_name": c, "cents": amt})
        bal[d] += amt
        bal[c] -= amt
    return out


def settle(net, people):
    order = {p: i for i, p in enumerate(people)}
    nz = [p for p in people if net[p] != 0]
    g = greedy(nz, net, order)
    method = {"people_settling": len(nz), "greedy": len(g), "fewest": len(g), "searched": False}
    n = len(nz)
    if 0 < n <= 12:
        vals = [net[p] for p in nz]
        N = 1 << n
        sums = [0] * N
        for m in range(1, N):
            lb = m & -m
            sums[m] = sums[m ^ lb] + vals[lb.bit_length() - 1]
        dp = [-1] * N
        choice = [0] * N
        dp[0] = 0
        for m in range(1, N):
            if sums[m] != 0:
                continue
            low = m & -m
            rest = m ^ low
            s = rest
            best, bc = -1, 0
            while True:
                sub = s | low
                if sums[sub] == 0 and dp[m ^ sub] >= 0 and dp[m ^ sub] + 1 > best:
                    best, bc = dp[m ^ sub] + 1, sub
                if s == 0:
                    break
                s = (s - 1) & rest
            dp[m], choice[m] = best, bc
        fewest = n - dp[N - 1]
        method.update(searched=True, fewest=fewest)
        if fewest < len(g):
            out, m = [], N - 1
            while m:
                sub = choice[m]
                grp = [nz[i] for i in range(n) if sub >> i & 1]
                out += greedy(grp, net, order)
                m ^= sub
            g = sorted(out, key=lambda t: (-t["cents"], order[t["from_name"]]))
    return g, method


# ---------- output ----------

def digest(L):
    s = L["symbol"]
    m = lambda v, signed=False: money(round(v * 100), s, signed)
    out = [f"{L['trip']}: {len(L['people'])} people, {L['expense_count']} expenses ({L['counted_count']} counted), "
           f"total {m(L['total'])}{' ' + L['currency'] if L['currency'] else ''}",
           f"Shares range from {m(L['spend_range']['min']['share'])} ({L['spend_range']['min']['name']}) to "
           f"{m(L['spend_range']['max']['share'])} ({L['spend_range']['max']['name']})"]
    for p in L["per_person"]:
        out.append(f"  {p['name']}: paid {m(p['paid'])}, share {m(p['share'])}, net {m(p['net'], True)}")
    tm = L["transfer_method"]
    out.append(f"Transfers: {len(L['transfers'])} (fewest possible; checked {'by search' if tm['searched'] else 'greedy only'})"
               if L["transfers"] else "Transfers: none, everyone is even")
    for t in L["transfers"]:
        out.append(f"  {t['from']} -> {t['to']} {m(t['amount'])}   note: \"{t['note']}\"")
    for x in L["expenses"]:
        inf = x.get("inferred_from_subtotal")
        if inf:
            out.append(f"  ~ inferred_from_subtotal: line {inf['line']} '{inf['description']}' = {m(inf['amount'])} "
                       f"(printed subtotal {m(inf['subtotal'])} - readable items {m(inf['readable_items'])})")
    if L["flags"]:
        out.append(f"Check these ({len(L['flags'])}):")
        for f in L["flags"]:
            out.append(f"  - {f['kind']}: {f['detail']}")
    for a in L["assumptions"]:
        out.append(f"  * {a}")
    return "\n".join(out)


def cell(v):
    """Text a spreadsheet won't run as a formula ('=SUM(...)' typed as an expense name stays text)."""
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in ("=", "+", "@") or (v[:1] == "-" and not re.fullmatch(r"-\d+(?:\.\d+)?", v)) else v


def write_csvs(L, out):
    """Two spreadsheets next to ledger.json: every expense with each person's share, and the settle-up payments.
    Payment notes only: the skill never sends or requests money."""
    people = L["people"]
    with open(out / "ledger.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "description", "paid_by", "amount", "split_among", "status"] + [cell(f"{p} share") for p in people] + ["notes"])
        for x in L["expenses"]:
            counted = x["status"] == "counted"
            notes = []
            inf = x.get("inferred_from_subtotal")
            if inf:
                notes.append(f"'{inf['description']}' {inf['amount']:.2f} worked out from the printed subtotal {inf['subtotal']:.2f}")
            if not counted:
                notes.append("not in the balances yet")
            w.writerow([cell(x.get("date")), cell(x["description"]), cell(x["payer"]),
                        f"{x['amount']:.2f}" if counted and x["amount"] is not None else "",
                        cell("; ".join(x["participants"]) if counted else ""), x["status"]]
                       + [f"{x['shares'][p]:.2f}" if counted and p in x["shares"] else "" for p in people] + [cell("; ".join(notes))])
    with open(out / "settle_up.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["from", "to", "amount", "note"])
        for t in L["transfers"]:
            w.writerow([cell(t["from"]), cell(t["to"]), f"{t['amount']:.2f}", cell(t["note"])])
    return [out / "ledger.csv", out / "settle_up.csv"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("expenses", nargs="?", help="text file of expenses ('-' for stdin)")
    ap.add_argument("--out", default=".split")
    ap.add_argument("--demo", action="store_true", help="run the made-up Tahoe weekend sample")
    a = ap.parse_args(argv)
    try:
        if a.demo or not a.expenses:
            if not a.demo:
                print("no file given, running the demo (samples/tahoe-weekend.txt)", file=sys.stderr)
            text = (ROOT / "samples" / "tahoe-weekend.txt").read_text(encoding="utf-8")
        elif a.expenses == "-":
            text = sys.stdin.read()
        else:
            text = Path(a.expenses).read_text(encoding="utf-8-sig")
        ledger = build(text)
    except FileNotFoundError:
        print(f"error: no file at {a.expenses}", file=sys.stderr)
        return 2
    except SplitError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "ledger.json").write_text(json.dumps(ledger, indent=1, ensure_ascii=False), encoding="utf-8")
    files = write_csvs(ledger, out)
    print(digest(ledger))
    print(f"Saved {out}/ledger.json")
    print("Export: " + ", ".join(str(f) for f in files))
    return 0


if __name__ == "__main__":
    sys.exit(main())
