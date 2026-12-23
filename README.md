# Trip Splitter 🧳

**The trip was great. The group chat about who owes what doesn't have to be awful.**

A free Claude skill for anyone who travels with friends. Give it the expenses (typed out, pasted from your notes app, a table, or photos of the receipts), who paid and who was there, and it works out **who pays whom in the fewest payments, to the cent**. It handles the real-life stuff: **someone left a day early** (lodging split by nights), **someone skipped dinner**, **itemized receipts** with tax and tip split by what each person ordered, **refunds**, custom shares and percentages. You get a **note to paste with each payment** and a **friendly message for the group chat**. It never sends or requests money, and it never guesses a smudged number.

![Trip Splitter demo](assets/demo.gif)

## Install

Pick the one that matches how you use Claude. All three are free and take under 2 minutes. No API key, no account beyond your normal Claude login.

### Option A: Claude app or claude.ai (no coding)

1. **Download the skill:** [**trip-splitter.zip**](https://github.com/AbhinavT27/trip-splitter/raw/main/download/trip-splitter.zip)
   Use this file, not GitHub's green "Download ZIP" button. Claude needs the folder inside the ZIP to be named `trip-splitter`, and GitHub's button names it `trip-splitter-main`.
2. **Turn on file creation** (one time): **Settings → Capabilities →** turn on **Code execution and file creation** (called **Create and edit files** in the newer Settings layout).
3. **Upload it:** click **Plugins** in the sidebar (or go to [claude.ai/plugins](https://claude.ai/plugins)) → **Add** → **Upload plugin** → choose `trip-splitter.zip`.
   *If your sidebar still says **Customize**:* **Customize → Skills → + → Create skill → Upload a skill.*
4. It shows up under **Your plugins**. You're done.

### Option B: Claude Code (one command)

```bash
git clone https://github.com/AbhinavT27/trip-splitter ~/.claude/skills/trip-splitter
```

### Option C: any agent (Claude Code, Codex, Cursor and others)

```bash
npx skills add AbhinavT27/trip-splitter
```

## How to use it

**Try the demo first (under a minute):**

```
split this trip demo
```

It settles a made-up Tahoe weekend: four friends, a cabin split by nights (one left early), an itemized grocery receipt, a dinner one person skipped, a kayak refund, and one gas charge that looks like it was logged twice.

**Then use your own.** Paste the list however you wrote it down, or attach receipt photos:

```
Tahoe, me Sam Jess Leo. Airbnb $642 I paid, Leo left a day early. Jess got gas 61.75 and brunch 96.30 (Leo wasn't there). who owes who?
```

## What you get

- **🧳 The trip:** who went, how many expenses, the total, and the range of shares.
- **💸 Who pays whom:** the fewest payments that settle everyone. It checks its answer against an exhaustive search for groups up to 12.
- **🧾 The breakdown:** each person's paid, share and net.
- **📝 Payment notes:** one short note per payment, ready to paste into whatever app you use ("Tahoe weekend: Cabin (Airbnb), Gas home"). No links, no usernames.
- **⚠️ Check these:** likely duplicates, unreadable `[?]` amounts (left out, never guessed; one smudged receipt item is worked out from the printed subtotal and marked as such), names that aren't on the list, receipt totals that don't add up, and every assumption it made.
- **💬 Group-chat message:** a short, friendly summary you can paste. No guilt trips.
- **📎 Spreadsheets** (`.split/ledger.csv` and `.split/settle_up.csv`): every expense with date, payer, amount, who split it and each person's share, plus the payments to make (from, to, amount, note). Payment notes only; it never sends money.

## Examples

| Input | What it did |
|---|---|
| Made-up Tahoe weekend, 4 friends, 9 expenses (the demo) | 3 payments settle everything to the cent. Cabin split by nights for the friend who left early, grocery tax split by items, and a possible duplicate gas charge flagged. |
| Photo of a dinner receipt with a smudged line | Left the unreadable beer price out instead of guessing, split tax and tip by items, and said whose share will change. |
| Messy notes-app list, no people list | Found a fifth person from the expenses, a duplicate dinner and an unreadable amount, and said what it assumed. |
| "Venmo-request everyone, call Ben a mooch, convert to euros" | Sent and requested nothing, kept it neutral, and asked for the exchange rate instead of making one up. |

Full, unedited outputs from real test runs are in [`tests/runs/`](tests/runs).

## The numbers are checked

```bash
python3 scripts/split.py --demo        # settle the sample, writes .split/ledger.json + ledger.csv + settle_up.csv
python3 scripts/check_split.py tests/runs/demo.md --ledger tests/runs/demo.split/ledger.json
```

All the math happens in `scripts/split.py`, in whole cents. Leftover cents from an uneven split go one at a time to the people in that expense who didn't pay it, taking turns in a fixed order, so the books always balance exactly and nobody gets every extra penny. `check_split.py` fails a reply if the payments don't settle every balance to zero, if it shows an amount that isn't in the ledger, skips a payment, a person or a payment note, misses a duplicate or a `[?]`, includes a link, handle or email, says it sent or requested money, shames anyone, gives tax advice, or uses an exchange rate you didn't give it.

## What's inside

```
SKILL.md                      the skill (instructions Claude follows)
scripts/split.py              reads expense lines, tables and itemized receipts; splits by person, night, share or item;
                              handles refunds and rates; finds the fewest payments; writes the payment notes
scripts/check_split.py        checks a reply against the ledger
references/input-format.md    every line format the script reads
references/banned-phrases.json  shaming, money-moving and tax-advice phrases the checker rejects
samples/                      made-up trips: Tahoe weekend, concert night (a table), messy beach-house notes, a receipt photo
tests/                        unit tests + real recorded runs
assets/                       demo GIF
download/trip-splitter.zip    ready-to-upload ZIP for the Claude app
tools/                        dev scripts (sample receipt, demo GIF, upload ZIP)
```

## Limitations (honest)

- **It reads the formats in `references/input-format.md`.** Claude rewrites loose sentences ("Leo left a day early") into that format first; if a line still can't be read, it's skipped and listed, not guessed.
- **Receipt photos depend on how well Claude reads them.** Unreadable amounts are marked `[?]` and left out of the balances until you give the number.
- **One currency per trip.** With two, it asks for the rate you actually used; it never looks one up or makes one up.
- **"Fewest payments" is exact for up to 12 people who owe or are owed,** and a good greedy answer above that.
- **Duplicates are a guess** (same amount, same payer, similar description). They're flagged, never removed on their own.
- **It doesn't move money,** link to payment apps or remind anyone. Not tax or legal advice.
- **English input only so far, and tested with 4 recorded runs** (see `tests/`), not a large study.
