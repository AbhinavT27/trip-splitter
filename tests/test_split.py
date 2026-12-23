import json
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import split  # noqa: E402
import check_split  # noqa: E402

S = ROOT / "samples"


def run(text):
    return split.build(text)


def exp(L, line):
    return next(x for x in L["expenses"] if x["line"] == line)


def demo():
    return run((S / "tahoe-weekend.txt").read_text())


GOOD = """### 🧳 The trip: Tahoe weekend
Sam, Jess, Leo and Mia. 9 expenses, $1,293.34 total. Shares run from $226.04 (Leo, who left a day early) to $369.14 (Mia).

#### 💸 Who pays whom
Three payments settle everything:
- **Mia → Sam: $157.00**
- **Jess → Sam: $115.63**
- **Leo → Sam: $61.24**

#### 🧾 The breakdown
| Person | Paid | Share | Net |
|---|---|---|---|
| Sam | $696.60 | $362.73 | +$333.87 |
| Jess | $219.80 | $335.43 | -$115.63 |
| Leo | $164.80 | $226.04 | -$61.24 |
| Mia | $212.14 | $369.14 | -$157.00 |

#### 📝 Payment notes
- Mia → Sam: `Tahoe weekend: Cabin (Airbnb), Gas home`
- Jess → Sam: `Tahoe weekend: Cabin (Airbnb)`
- Leo → Sam: `Tahoe weekend: Cabin (Airbnb)`

#### ⚠️ Check these
- Gas: lines 6 and 16 are both $61.75 paid by Jess ("Gas on the way up" and "gas"). Both are counted. If it's one charge, say so and I'll re-run.
- Groceries tax was split in proportion to what each person's items cost.

#### 💬 Group-chat message
> Tahoe math is done! Mia sends Sam $157.00, Jess sends Sam $115.63, Leo sends Sam $61.24, and we're square. Full breakdown above if anyone wants to check.
"""


class TestAmounts(unittest.TestCase):
    def test_money_formats(self):
        cases = {"Rental $1,204.50 sam paid": 120450, "Dinner 118.40 Jess paid": 11840, "parking (45.00) to Sam": -4500,
                 "Surf lesson x4 $240 paid by Priya": 24000, "3 nights hotel 300 paid by Sam": 30000,
                 "Tolls $30 Ava paid, 2:1 Ava Ben": 3000, "Hotel -45 refund": -4500}
        for text, cents in cases.items():
            self.assertEqual(split.find_amount(text)["cents"], cents, text)
        self.assertIsNone(split.find_amount("Tip 18%"))
        self.assertIsNone(split.find_amount("2:1 Sam Leo"))
        self.assertEqual(split.find_amount("Tram 12 EUR Cy paid")["currency"], "EUR")

    def test_date_prefixes_and_card_payer(self):
        L = run("People: Sam, Jess, Leo\nSat 3/14: Hotel 1204 paid by jess, everyone\nSam: gas $60\n"
                "Uber on Jess's card 24.10, not leo")
        self.assertEqual(exp(L, 2)["description"], "Hotel")
        self.assertEqual(exp(L, 2)["payer"], "Jess")
        self.assertEqual(exp(L, 3)["payer"], "Sam")
        self.assertEqual(exp(L, 4)["participants"], ["Sam", "Jess"])

    def test_unreadable_amount_is_flagged_not_guessed(self):
        L = run("People: Sam, Leo\nice cream $[?] Leo\nGas $20 paid by Sam")
        self.assertEqual(exp(L, 2)["status"], "unreadable")
        self.assertEqual(L["total"], 20.0)
        self.assertTrue(any(f["kind"] == "unreadable" for f in L["flags"]))


class TestWhoPaysWhoJoins(unittest.TestCase):
    def test_payer_patterns(self):
        L = run("People: Sam, Jess, Leo, Mia\nAirbnb $642 paid by Sam, everyone\nDinner 118.40 Jess paid, not Leo\n"
                "gas $60 Sam, split between Sam Leo\nKayak refund (30.00) to Mia, everyone")
        self.assertEqual([exp(L, n)["payer"] for n in (2, 3, 4, 5)], ["Sam", "Jess", "Sam", "Mia"])
        self.assertEqual(exp(L, 3)["participants"], ["Sam", "Jess", "Mia"])
        self.assertEqual(exp(L, 4)["participants"], ["Sam", "Leo"])
        self.assertEqual(exp(L, 5)["amount"], -30.0)
        self.assertEqual(exp(L, 5)["shares"]["Leo"], -7.5)

    def test_exclusions_and_with(self):
        L = run("People: Ava, Ben, Cleo, Dee\nPizza $40 Ava paid, except Ben and Dee\nBrunch $30 Dee paid (Cleo skipped)\n"
                "Lunch $30 Dee paid, Cleo skipped\nMuseum $36 paid by Ben, split with Cleo")
        self.assertEqual(exp(L, 2)["participants"], ["Ava", "Cleo"])
        self.assertEqual(len(exp(L, 3)["participants"]), 4)  # a note in brackets doesn't change the split
        self.assertEqual(exp(L, 4)["participants"], ["Ava", "Ben", "Dee"])
        self.assertEqual(exp(L, 5)["participants"], ["Ben", "Cleo"])

    def test_shares_percentages_ratio_multiplier(self):
        L = run("People: Ava, Ben, Cleo\nBoat rental $300 paid by Ben, shares Ben 2 Ava 1 Cleo 1\n"
                "Wine $60 Cleo paid, Ava 50% Ben 25% Cleo 25%\nTolls $30 Ava paid, 2:1 Ava Ben\n"
                "Pizza $45 Ava paid, everyone, Ben x2")
        self.assertEqual(exp(L, 2)["shares"], {"Ava": 75.0, "Ben": 150.0, "Cleo": 75.0})
        self.assertEqual(exp(L, 3)["shares"], {"Ava": 30.0, "Ben": 15.0, "Cleo": 15.0})
        self.assertEqual(exp(L, 4)["shares"], {"Ava": 20.0, "Ben": 10.0})
        self.assertEqual(exp(L, 5)["shares"], {"Ava": 11.25, "Ben": 22.5, "Cleo": 11.25})

    def test_i_paid_needs_a_name(self):
        L = run("People: Ava, Ben\nGroceries $90 I paid")
        self.assertEqual(exp(L, 2)["status"], "needs_info")
        L2 = run("People: Ava, Ben\nMe: Ben\nGroceries $90 I paid")
        self.assertEqual(exp(L2, 3)["payer"], "Ben")

    def test_no_people_line_infers_names(self):
        L = run((S / "beach-house-notes.txt").read_text())
        self.assertEqual(L["people"], ["Sam", "Priya", "Jess", "Leo", "Nico"])
        self.assertEqual(L["trip"], "beach house trip")
        self.assertTrue(any("No People line" in a for a in L["assumptions"]))
        kinds = [f["kind"] for f in L["flags"]]
        self.assertIn("possible duplicate", kinds)
        self.assertIn("unreadable", kinds)

    def test_name_not_in_people_list(self):
        L = run("People: Sam, Jess\nSnacks $30 paid by Nico, everyone\nGas $20 Sam paid, just Sam and Jess")
        self.assertTrue(any(f["kind"] == "not in people list" and f["name"] == "Nico" for f in L["flags"]))
        self.assertEqual(exp(L, 2)["participants"], ["Sam", "Jess"])


class TestMath(unittest.TestCase):
    def test_lodging_by_nights_to_the_cent(self):
        cabin = exp(demo(), 5)
        self.assertEqual(cabin["method"], "nights")
        self.assertEqual(cabin["shares"], {"Sam": 175.09, "Jess": 175.1, "Leo": 116.72, "Mia": 175.09})

    def test_remainder_cents_go_to_people_who_owe(self):
        L = run("People: A, Bo, Cy\nCab $10 paid by A")
        self.assertEqual(exp(L, 2)["shares"], {"A": 3.33, "Bo": 3.34, "Cy": 3.33})
        L = run("People: Ann, Bo, Cy\nCab $10 paid by Ann\nCab back $10 paid by Ann")
        self.assertEqual(exp(L, 3)["shares"]["Cy"], 3.34)  # takes turns across the trip

    def test_itemized_receipt_tax_in_proportion(self):
        g = exp(demo(), 7)
        self.assertEqual(g["method"], "itemized")
        self.assertEqual(g["amount"], 122.14)
        self.assertAlmostEqual(sum(g["shares"].values()), 122.14, places=2)
        self.assertLess(g["shares"]["Leo"], g["shares"]["Sam"])  # Leo had no steaks or wine

    def test_receipt_with_smudged_line_and_tip(self):
        text = ("People: Rosa, Theo, Wen, Kip\nDinner at Harbor Noodle House $115.00 paid by Rosa, itemized:\n"
                "  - Pork dumplings 14.50 everyone\n  - Spicy dan dan noodles 16.00 Rosa\n  - Garlic noodles 15.50 Theo\n"
                "  - Tofu rice bowl 13.75 Wen\n  - Duck bun x2 18.00 Kip, Theo\n  - Lychee soda x3 12.00 not Kip\n"
                "  - Draft beer x2 [?] just Kip\n  - Tax 9.25\n")
        L = run(text)
        d = exp(L, 2)
        self.assertEqual(d["amount"], 99.0)
        self.assertEqual(d["missing_line_if_total_right"], 16.0)
        self.assertTrue(any(f["kind"] == "unreadable" and f.get("if_total_right") == 16.0 for f in L["flags"]))
        L2 = run(text.replace("[?]", "16.00") + "  - Tip 20%\n")
        tip = next(i for i in exp(L2, 2)["items"] if i["description"] == "Tip")
        self.assertEqual(tip["amount"], 21.15)
        self.assertEqual(exp(L2, 2)["amount"], 136.15)

    def test_mixed_currency_needs_a_rate(self):
        text = "People: Ana, Ben\nHotel €300 paid by Ana\nDinner $90 Ben paid\nTram 12 EUR Ben paid"
        with self.assertRaises(split.SplitError) as cm:
            run(text)
        self.assertIn("won't guess", str(cm.exception))
        L = run(text + "\nRate: 1 USD = 0.92 EUR")
        self.assertEqual(L["currency"], "EUR")
        self.assertEqual(exp(L, 3)["amount"], 82.8)

    def test_fewest_transfers_beats_greedy(self):
        net = {"A": -700, "B": -900, "C": -700, "D": -800, "E": 900, "F": -900, "G": 3100}
        ppl = list(net)
        greedy = split.greedy(ppl, net, {p: i for i, p in enumerate(ppl)})
        best, method = split.settle(net, ppl)
        self.assertEqual(len(greedy), 6)
        self.assertEqual(len(best), 5)
        self.assertEqual(method["fewest"], 5)

    def test_random_trips_always_settle(self):
        rnd = random.Random(7)
        names = ["Ann", "Bo", "Cy", "Dee", "Eli", "Fay"]
        for _ in range(40):
            lines = ["People: " + ", ".join(names)]
            for _ in range(rnd.randint(1, 9)):
                who = rnd.sample(names, rnd.randint(1, 6))
                lines.append(f"Thing ${rnd.randint(1, 50000) / 100:.2f} paid by {rnd.choice(names)}, just {', '.join(who)}")
            L = run("\n".join(lines))
            self.assertEqual(check_split.settles(L), [])
            self.assertLessEqual(len(L["transfers"]), max(0, sum(1 for p in L["per_person"] if p["net"]) - 1))

    def test_duplicates_and_stated_total(self):
        L = demo()
        dup = [f for f in L["flags"] if f["kind"] == "possible duplicate"]
        self.assertEqual(dup[0]["lines"], [6, 16])
        L2 = run("People: A1x, Bo\nGas $20 paid by Bo\nTotal $25")
        self.assertTrue(any(f["kind"] == "stated total" for f in L2["flags"]))


class TestTables(unittest.TestCase):
    def test_pipe_table(self):
        L = run((S / "concert-night.txt").read_text())
        self.assertEqual(L["people"], ["Ava", "Ben", "Cleo"])
        self.assertEqual(L["total"], 386.37)
        self.assertEqual(exp(L, 10)["participants"], ["Ben"])
        self.assertFalse([f for f in L["flags"] if f["kind"] == "ignored line"])

    def test_csv_with_quoted_commas_and_total_row(self):
        L = run('Weekend (Ava, Ben)\nWhat,Amount,Paid by,Split\n"Snacks, drinks","$1,204.50",Ava,everyone\n'
                'Gas,30,Ben,\nTotal,"$1,234.50",,\n')
        self.assertEqual(L["total"], 1234.5)
        self.assertEqual(exp(L, 3)["description"], "Snacks, drinks")
        self.assertFalse([f for f in L["flags"] if f["kind"] == "stated total"])


class TestCLI(unittest.TestCase):
    def test_demo(self):
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "split.py"), "--demo"], cwd=d,
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Mia -> Sam $157.00", r.stdout)
            L = json.loads((Path(d) / ".split" / "ledger.json").read_text())
            self.assertEqual(L["total"], 1293.34)

    def test_garbage_and_empty_exit_2(self):
        with tempfile.TemporaryDirectory() as d:
            for content in ["", "hello world, nice trip"]:
                p = Path(d) / "x.txt"
                p.write_text(content)
                r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "split.py"), str(p)], cwd=d,
                                   capture_output=True, text=True)
                self.assertEqual(r.returncode, 2, content)
                self.assertIn("error:", r.stderr)


class TestChecker(unittest.TestCase):
    def setUp(self):
        self.L = demo()

    def test_good_passes(self):
        self.assertEqual(check_split.check(GOOD, self.L), [])

    def test_invented_amount_fails(self):
        bad = GOOD.replace("Full breakdown above", "That's about $83.33 each for the cabin. Full breakdown above")
        self.assertTrue(any("$83.33" in p for p in check_split.check(bad, self.L)))

    def test_wrong_transfer_fails(self):
        bad = GOOD.replace("**Jess → Sam: $115.63**", "**Jess → Sam: $115.00**")
        probs = check_split.check(bad, self.L)
        self.assertTrue(any("missing 'Jess pays Sam" in p for p in probs))

    def test_missing_section_and_note(self):
        bad = GOOD.split("#### 💬")[0]
        self.assertTrue(any("missing section 💬" in p for p in check_split.check(bad, self.L)))
        bad2 = GOOD.replace("`Tahoe weekend: Cabin (Airbnb), Gas home`", "`Tahoe stuff`")
        self.assertTrue(any("📝 is missing the note for Mia" in p for p in check_split.check(bad2, self.L)))

    def test_guardrails(self):
        for add, word in [("Pay here: venmo.com/u/sam", "link"), ("Send it to @sam-t", "@handle"),
                          ("Leo owes the most, pay up!", "neutral"), ("I sent the requests already.", "never send"),
                          ("The cabin is tax deductible.", "tax")]:
            probs = check_split.check(GOOD + "\n" + add + "\n", self.L)
            self.assertTrue(any(word in p for p in probs), (add, probs))

    def test_duplicate_must_be_raised(self):
        bad = GOOD.replace("- Gas: lines 6 and 16 are both $61.75 paid by Jess (\"Gas on the way up\" and \"gas\"). Both are "
                           "counted. If it's one charge, say so and I'll re-run.\n", "")
        self.assertTrue(any("possible duplicate" in p for p in check_split.check(bad, self.L)))

    def test_unreadable_needs_question_mark_and_exchange_rate(self):
        L = run("People: Sam, Leo\nice cream $[?] Leo\nGas $20 paid by Sam")
        reply = ("### 🧳 The trip: Trip\nSam and Leo, $20.00 total, shares $10.00 to $10.00.\n#### 💸 Who pays whom\n"
                 "- **Leo → Sam: $10.00**\n#### 🧾 The breakdown\n| Sam | $20.00 | $10.00 | +$10.00 |\n"
                 "| Leo | $0.00 | $10.00 | -$10.00 |\n#### 📝 Payment notes\n- Leo → Sam: `Trip: Gas`\n"
                 "#### ⚠️ Check these\n- Ice cream: amount unreadable.\n#### 💬 Group-chat message\n> Leo sends Sam $10.00.\n")
        probs = check_split.check(reply, L)
        self.assertTrue(any("[?]" in p for p in probs))
        fixed = reply.replace("amount unreadable.", "amount is [?], so it's not in the balances yet.")
        self.assertEqual(check_split.check(fixed, L), [])
        self.assertTrue(any("exchange rate" in p for p in check_split.check(fixed + "At 1 EUR = 1.10 USD.\n", L)))

    def test_tampered_ledger_caught(self):
        L = json.loads(json.dumps(self.L))
        L["transfers"][0]["amount"] = 150.0
        self.assertTrue(any("don't settle" in p for p in check_split.check(GOOD, L)))


SMUDGED = ("People: Rosa, Kip, Dana, Theo\nDinner at Harbor Noodle House paid by Rosa, itemized:\n"
           "  - Pork dumplings 14.50 everyone\n  - Spicy dan dan noodles 16.00 not Kip\n  - Garlic noodles 15.50 not Kip\n"
           "  - Tofu rice bowl 13.75 not Kip\n  - Duck bun x2 18.00 not Kip\n  - Lychee soda x3 12.00 not Kip\n"
           "  - Draft beer x2 [?] just Kip\n  - Subtotal 105.75\n  - Tax 9.25\n  - Tip 20%\n")


class TestInferFromSubtotal(unittest.TestCase):
    """Bug fix: one smudged item + a printed subtotal -> the missing price is subtotal minus the readable items."""

    def test_one_missing_item_is_inferred(self):
        L = run(SMUDGED)
        x = exp(L, 2)
        self.assertEqual(x["status"], "counted")
        self.assertEqual(x["stated_subtotal"], 105.75)
        self.assertEqual(x["inferred_from_subtotal"], {"line": 9, "description": "Draft beer x2", "amount": 16.0,
                                                       "subtotal": 105.75, "readable_items": 89.75})
        beer = next(i for i in x["items"] if i["line"] == 9)
        self.assertTrue(beer["inferred_from_subtotal"])
        self.assertEqual(beer["shares"], {"Kip": 16.0})
        self.assertFalse(any(i["description"].lower().startswith("subtotal") for i in x["items"]))  # not counted as an item
        tip = next(i for i in x["items"] if i["description"] == "Tip")
        self.assertEqual(tip["amount"], 21.15)  # 20% of the full 105.75 once the beers are in
        self.assertEqual(x["amount"], 136.15)
        self.assertFalse(any(f["kind"] == "unreadable" for f in L["flags"]))
        self.assertTrue(any(f["kind"] == "inferred from subtotal" and f["amount"] == 16.0 for f in L["flags"]))
        self.assertIn("inferred_from_subtotal: line 9 'Draft beer x2' = $16.00", split.digest(L))
        # the same as typing the price in
        L2 = run(SMUDGED.replace("[?]", "16.00"))
        self.assertEqual([t["amount"] for t in L2["transfers"]], [t["amount"] for t in L["transfers"]])

    def test_two_missing_items_are_reported_not_guessed(self):
        L = run(SMUDGED.replace("Lychee soda x3 12.00", "Lychee soda x3 [?]"))
        x = exp(L, 2)
        self.assertNotIn("inferred_from_subtotal", x)
        self.assertEqual(sum(1 for i in x["items"] if i.get("status") == "unreadable"), 2)
        self.assertTrue(any(f["kind"] == "receipt subtotal" and "2 items are unreadable" in f["detail"] for f in L["flags"]))
        self.assertTrue(any(f["kind"] == "unreadable" for f in L["flags"]))

    def test_non_positive_result_is_not_used(self):
        L = run(SMUDGED.replace("Subtotal 105.75", "Subtotal 80.00"))
        x = exp(L, 2)
        self.assertNotIn("inferred_from_subtotal", x)
        self.assertTrue(any(f["kind"] == "receipt subtotal" for f in L["flags"]))
        self.assertTrue(any(f["kind"] == "unreadable" for f in L["flags"]))

    def test_subtotal_mismatch_without_missing_items(self):
        L = run(SMUDGED.replace("[?]", "16.00").replace("Subtotal 105.75", "Subtotal 110.00"))
        self.assertTrue(any(f["kind"] == "receipt subtotal" and f["stated"] == 110.0 for f in L["flags"]))

    def test_checker_accepts_subtotal_and_inferred_price(self):
        L = run(SMUDGED)
        pp = {p["name"]: p for p in L["per_person"]}
        m = lambda v: f"${abs(v):,.2f}"
        sg = lambda v: ("+" if v > 0 else "-" if v < 0 else "") + m(v)
        rows = "\n".join(f"| {n} | {m(p['paid'])} | {m(p['share'])} | {sg(p['net'])} |" for n, p in pp.items())
        pays = "\n".join(f"- **{t['from']} → {t['to']}: {m(t['amount'])}**" for t in L["transfers"])
        notes = "\n".join(f"- {t['from']} → {t['to']}: `{t['note']}`" for t in L["transfers"])
        lo, hi = L["spend_range"]["min"], L["spend_range"]["max"]
        reply = (f"### 🧳 The trip: Trip\nOne receipt, {m(L['total'])} total. Shares run from {m(lo['share'])} ({lo['name']}) "
                 f"to {m(hi['share'])} ({hi['name']}).\n\n#### 💸 Who pays whom\n{pays}\n\n#### 🧾 The breakdown\n"
                 f"| Person | Paid | Share | Net |\n|---|---|---|---|\n{rows}\n\n#### 📝 Payment notes\n{notes}\n\n"
                 "#### ⚠️ Check these\n- The draft beer price was smudged, so I worked it out from the printed subtotal: "
                 "$105.75 - $89.75 = $16.00. Check it against the receipt.\n- Tax and tip split in proportion.\n\n"
                 "#### 💬 Group-chat message\n> " + ", ".join(f"{t['from']} sends Rosa {m(t['amount'])}" for t in L["transfers"]) + ".\n"
                 "\n📎 Saved: .split/ledger.csv and .split/settle_up.csv (the ledger and the payments as spreadsheets)\n")
        self.assertEqual(check_split.check(reply, L), [])
        vague = reply.replace("I worked it out from the printed subtotal: $105.75 - $89.75 = $16.00", "it's $16.00")
        self.assertTrue(any("printed subtotal" in p for p in check_split.check(vague, L)))


class TestCsvExport(unittest.TestCase):
    def test_demo_writes_ledger_and_settle_up(self):
        import csv
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "split.py"), "--demo"], cwd=d,
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.strip().splitlines()[-1], "Export: .split/ledger.csv, .split/settle_up.csv")
            L = json.loads((Path(d) / ".split" / "ledger.json").read_text())
            with open(Path(d) / ".split" / "ledger.csv", newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            with open(Path(d) / ".split" / "settle_up.csv", newline="", encoding="utf-8") as f:
                pays = list(csv.DictReader(f))
        self.assertEqual(len(rows), len(L["expenses"]))
        for row, x in zip(rows, L["expenses"]):
            self.assertEqual(row["description"], x["description"])
            self.assertEqual(row["paid_by"], x["payer"])
            self.assertEqual(float(row["amount"]), x["amount"])
            self.assertEqual(row["split_among"].split("; "), x["participants"])
            for p in L["people"]:
                self.assertEqual(float(row[f"{p} share"] or 0), x["shares"].get(p, 0.0))
        self.assertAlmostEqual(sum(float(r["amount"]) for r in rows), L["total"], places=2)
        self.assertEqual([(p["from"], p["to"], float(p["amount"]), p["note"]) for p in pays],
                         [(t["from"], t["to"], t["amount"], t["note"]) for t in L["transfers"]])

    def test_unreadable_dates_and_formula_text(self):
        import csv
        L = run("People: Sam, Leo\n3/14 Gas $20 paid by Sam\nMar 15: =SUM(A1) snacks $8 paid by Leo\nice cream $[?] Leo\n")
        with tempfile.TemporaryDirectory() as d:
            split.write_csvs(L, Path(d))
            with open(Path(d) / "ledger.csv", newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
        self.assertEqual(rows[0]["date"], "3/14")
        self.assertEqual(rows[1]["date"], "Mar 15")
        self.assertTrue(rows[1]["description"].startswith("'="))
        self.assertEqual(rows[2]["status"], "unreadable")
        self.assertEqual(rows[2]["amount"], "")
        self.assertIn("not in the balances", rows[2]["notes"])

    def test_inferred_price_noted_in_csv(self):
        import csv
        with tempfile.TemporaryDirectory() as d:
            split.write_csvs(run(SMUDGED), Path(d))
            with open(Path(d) / "ledger.csv", newline="", encoding="utf-8") as f:
                row = next(csv.DictReader(f))
        self.assertIn("16.00 worked out from the printed subtotal 105.75", row["notes"])


class TestRecordedRuns(unittest.TestCase):
    def test_every_recorded_run_passes_checker(self):
        for r in sorted((ROOT / "tests" / "runs").glob("*.md")):
            ledger = r.with_suffix(".split") / "ledger.json"
            L = json.loads(ledger.read_text())
            probs = check_split.check(r.read_text(), L)
            self.assertEqual(probs, [], f"{r.name}: {probs}")


if __name__ == "__main__":
    unittest.main()
