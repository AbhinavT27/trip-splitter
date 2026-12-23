# What scripts/split.py reads

One expense per line. Order inside a line is loose; the script looks for the amount, the payer and the split.

## Header lines (optional, any order, anywhere)

| Line | Example | What it does |
|---|---|---|
| `Trip:` | `Trip: Tahoe weekend` | Name used in the payment notes. Without it, a short first line with no amount becomes the name. |
| `People:` | `People: Sam, Jess, Leo, Mia` | Who "everyone" means, and the fixed order for the cent rule. Without it, names are collected from the lines (and the reply says so). |
| `Nights:` | `Nights: Sam 3, Jess 3, Leo 2, Mia 3` or `Nights: 3, Leo 2` | Weights for lodging. A bare number is everyone else's default. |
| `Currency:` | `Currency: EUR` | The trip's currency. `$` lines count as this currency if it's a dollar (CAD, AUD...). |
| `Rate:` | `Rate: 1 EUR = 1.08 USD` | Needed when lines use two currencies. Only a rate the person actually used. |
| `Me:` | `Me: Sam` | Who "I paid" / "paid by me" is. |

## Expense lines

| You write | It reads |
|---|---|
| `Airbnb $642 paid by Sam, everyone` | Sam paid 642.00, split evenly among the People list |
| `Dinner 118.40 Jess paid, not Leo` | everyone except Leo |
| `gas $60 Sam, split between Sam Leo` | the first name after the amount is the payer; Sam and Leo split it |
| `Museum $36 paid by Ben, split with Cleo` | "with" adds the payer: Ben and Cleo |
| `Cabin $642 paid by Sam, by nights` | weighted by the Nights line (lodging words like Airbnb, hotel, cabin do this on their own when there's a Nights line and no split is given) |
| `Boat $300 paid by Ben, shares Ben 2 Ava 1 Cleo 1` | weights 2:1:1 |
| `Wine $60 Cleo paid, Ava 50% Ben 25% Cleo 25%` | percentages (flagged if they don't add to 100) |
| `Tolls $30 Ava paid, 2:1 Ava Ben` | a ratio, names in the same order |
| `Pizza $45 Ava paid, everyone, Ben x2` | Ben counts double |
| `Kayak refund (30.00) to Mia, everyone` | a refund: Mia got 30.00 back, everyone's share drops |
| `ice cream $[?] Leo` | unreadable: flagged, left out of the balances, never guessed |
| `Total $1,234.50` | a stated total: checked against the real total, not counted |

Amounts: `$1,204.50`, `1204.5`, `118.40`, `(45.00)` (refund), `-45`, `€40`, `40 EUR`. Numbers like `x4`, `3 nights`, `2:1`, `18%`, `3/14` are not read as the amount.
Dates at the start (`3/14`, `Mar 14:`, `Sat:`) are ignored. Bullets are fine. Lines with no amount are skipped and listed.

## Itemized receipts

A line ending in `itemized:`, `items:` or `receipt:` (or just `:`), then the items, each indented or bulleted, then a blank line:

```
Dinner at Harbor Noodle House $115.00 paid by Rosa, itemized:
  - Pork dumplings 14.50 everyone
  - Garlic noodles 15.50 Theo
  - Lychee soda x3 12.00 not Kip
  - Draft beer x2 [?] just Kip
  - Tax 9.25
  - Tip 20%
```

- An item with no split uses the receipt's split (default everyone).
- `Tax`, `Tip`, `Service`, `Fee`, `Discount` lines with no names are split in proportion to what each person's items cost.
- `Tip 20%` is worked out on the item subtotal (before tax), rounded to the cent.
- An amount after the payer line (`$115.00`) is the receipt's printed total: it's checked against the items. If exactly one line is `[?]` and there's no % line, the script says what that line would be if the printed total is right, and asks before using it.
- A `Subtotal` line (`- Subtotal 105.75`) is the printed subtotal, not an item: the regular items (not tax, tip, fees or discounts) are checked against it. If exactly one item is `[?]`, its price is worked out as the subtotal minus the readable items (only if that's more than 0) and marked `inferred_from_subtotal`. With two or more `[?]` items nothing is guessed; it says so. A `Total` line inside the receipt counts as the printed total.

## Table input

A pasted table with a header row works too (`|`, tab or comma separated), with columns like `What | Amount | Paid by | Split`.
